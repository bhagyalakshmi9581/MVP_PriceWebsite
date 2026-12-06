import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ImportRun, Offer, Product, utc_now
from app.schemas import FeedOffer


class FeedFileError(ValueError):
    pass


def load_feed(source: str) -> list[Any]:
    if source.startswith("gs://"):
        payload = _load_gcs_object(source)
    else:
        path = Path(source)
        if not path.is_file():
            raise FeedFileError(f"Feed file does not exist: {path}")
        if path.stat().st_size > settings.max_feed_file_bytes:
            raise FeedFileError(
                f"Feed file exceeds the {settings.max_feed_file_bytes}-byte size limit"
            )
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise FeedFileError(f"Feed file is not valid UTF-8 JSON: {error}") from error
    if not isinstance(payload, list):
        raise FeedFileError("Feed must be a JSON array")
    return payload


def _load_gcs_object(source: str) -> Any:
    parsed = urlparse(source)
    if not parsed.netloc or not parsed.path.lstrip("/"):
        raise FeedFileError("GCS source must have the form gs://bucket/object")
    try:
        from google.cloud import storage
    except ImportError as error:
        raise FeedFileError("Google Cloud Storage support is not installed") from error

    client = storage.Client()
    blob = client.bucket(parsed.netloc).blob(parsed.path.lstrip("/"))
    blob.reload()
    if blob.size is not None and blob.size > settings.max_feed_file_bytes:
        raise FeedFileError(
            f"Feed file exceeds the {settings.max_feed_file_bytes}-byte size limit"
        )
    try:
        return json.loads(blob.download_as_bytes().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FeedFileError(f"GCS object is not valid UTF-8 JSON: {error}") from error


def _validation_errors(payload: list[Any]) -> tuple[list[FeedOffer], list[dict[str, object]]]:
    valid: list[FeedOffer] = []
    errors: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()

    for row_number, raw in enumerate(payload, start=1):
        try:
            record = FeedOffer.model_validate(raw)
        except ValidationError as error:
            errors.append(
                {
                    "row": row_number,
                    "errors": [
                        {
                            "field": ".".join(str(part) for part in item["loc"]),
                            "message": item["msg"],
                        }
                        for item in error.errors()
                    ],
                }
            )
            continue

        key = (record.retailer.casefold(), record.product_id)
        if key in seen:
            errors.append(
                {
                    "row": row_number,
                    "errors": [
                        {
                            "field": "productId",
                            "message": "Duplicate retailer/productId in this feed",
                        }
                    ],
                }
            )
            continue
        seen.add(key)
        valid.append(record)

    return valid, errors


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def import_feed(
    session: Session,
    source: str,
    payload: list[Any],
    *,
    dry_run: bool = False,
) -> dict[str, object]:
    valid, errors = _validation_errors(payload)
    run = ImportRun(
        id=str(uuid4()),
        source=source,
        status="rejected" if errors else ("validated" if dry_run else "succeeded"),
        dry_run=dry_run,
        records_seen=len(payload),
        errors=errors,
        started_at=utc_now(),
    )
    if errors or dry_run:
        run.finished_at = utc_now()
        session.add(run)
        session.commit()
        return _report(run)

    created = updated = skipped_older = 0
    try:
        imported_at = utc_now()
        for record in valid:
            product = session.get(Product, record.gtin)
            if product is None:
                product = Product(
                    gtin=record.gtin,
                    name=record.product_name,
                    description=record.product_description,
                    image_url=record.image_url,
                )
                session.add(product)
                session.flush()
            else:
                if record.product_description is not None:
                    product.description = record.product_description
                if record.image_url is not None:
                    product.image_url = record.image_url

            offer = session.scalar(
                select(Offer).where(
                    Offer.retailer == record.retailer,
                    Offer.product_id == record.product_id,
                )
            )
            if offer is not None and _as_utc(offer.checked_at) > record.checked_at:
                skipped_older += 1
                continue

            if offer is None:
                offer = Offer(
                    id=str(uuid4()),
                    gtin=record.gtin,
                    product_id=record.product_id,
                    product_name=record.product_name,
                    retailer=record.retailer,
                    price=record.price,
                    shipping_price=record.shipping_price,
                    currency=record.currency,
                    availability=record.availability,
                    product_url=record.product_url,
                    checked_at=record.checked_at,
                    imported_at=imported_at,
                )
                session.add(offer)
                created += 1
            else:
                offer.gtin = record.gtin
                offer.product_name = record.product_name
                offer.price = record.price
                offer.shipping_price = record.shipping_price
                offer.currency = record.currency
                offer.availability = record.availability
                offer.product_url = record.product_url
                offer.checked_at = record.checked_at
                offer.imported_at = imported_at
                updated += 1

        run.created_count = created
        run.updated_count = updated
        run.skipped_older_count = skipped_older
        run.finished_at = utc_now()
        session.add(run)
        session.commit()
    except Exception:
        session.rollback()
        raise

    return _report(run)


def _report(run: ImportRun) -> dict[str, object]:
    return {
        "run_id": run.id,
        "source": run.source,
        "status": run.status,
        "dry_run": run.dry_run,
        "records_seen": run.records_seen,
        "created": run.created_count,
        "updated": run.updated_count,
        "skipped_older": run.skipped_older_count,
        "errors": run.errors,
    }


def run_import_command(source: str, *, dry_run: bool = False) -> dict[str, object]:
    from app.database import SessionLocal

    payload = load_feed(source)
    session = SessionLocal()
    try:
        return import_feed(session, source, payload, dry_run=dry_run)
    finally:
        session.close()
