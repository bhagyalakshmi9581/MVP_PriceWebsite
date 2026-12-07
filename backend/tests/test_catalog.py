from datetime import datetime, timedelta, timezone


def offer(
    retailer: str,
    product_id: str,
    price: int,
    *,
    gtin: str = "8806099035273",
    availability: str = "https://schema.org/InStock",
    checked_at: datetime | None = None,
) -> dict[str, object]:
    checked_at = checked_at or datetime.now(timezone.utc)
    return {
        "productId": product_id,
        "productName": "Samsung Galaxy A37 5G 128 GB, Awesome Charcoal",
        "gtin": gtin,
        "retailer": retailer,
        "price": price,
        "currency": "SEK",
        "availability": availability,
        "productUrl": f"https://{retailer.lower()}.example/products/{product_id}",
        "checkedAt": checked_at.isoformat(),
    }


def test_offers_with_same_gtin_are_grouped_and_lowest_in_stock_is_first(
    client, session_factory
):
    rows = [
        offer("POWER", "power-a37", 2989),
        offer("RetailerB", "retailer-b-a37", 2799),
        offer("RetailerC", "retailer-c-a37", 100, availability="https://schema.org/OutOfStock"),
    ]
    from app.feed_import import import_feed
    session = session_factory()
    try:
        report = import_feed(session, "test.json", rows)
        assert report["status"] == "succeeded"
    finally:
        session.close()

    response = client.get("/api/v1/products/8806099035273")
    assert response.status_code == 200
    product = response.json()
    assert product["lowest_price"] == "2799.00"
    assert [item["retailer"] for item in product["offers"]] == [
        "RetailerB",
        "POWER",
        "RetailerC",
    ]
    assert product["offers"][1]["product_name"] == "Samsung Galaxy A37 5G 128 GB, Awesome Charcoal"


def test_search_matches_retailer_product_name_and_description(client, session_factory):
    row = offer("POWER", "power-a37", 2989)
    row["productName"] = "Galaxy handset from POWER"
    row["productDescription"] = "Charcoal 5G smartphone"

    from app.feed_import import import_feed

    session = session_factory()
    try:
        import_feed(session, "search.json", [row])
    finally:
        session.close()

    assert len(client.get("/api/v1/products", params={"q": "handset"}).json()["results"]) == 1
    result = client.get("/api/v1/products", params={"q": "charcoal"}).json()["results"][0]
    assert result["description"] == "Charcoal 5G smartphone"


def test_feed_rejects_markdown_urls_without_importing(client, session_factory):
    row = offer("POWER", "power-a37", 2989)
    row["productUrl"] = "[https://power.example/a37](https://power.example/a37)"

    from sqlalchemy import select, func
    from app.feed_import import import_feed
    from app.models import Offer

    session = session_factory()
    try:
        report = import_feed(session, "bad.json", [row])
        assert report["status"] == "rejected"
        assert report["created"] == 0
        assert session.scalar(select(func.count(Offer.id))) == 0
    finally:
        session.close()


def test_import_updates_existing_offer_and_ignores_older_prices(session_factory):
    from sqlalchemy import select
    from app.feed_import import import_feed
    from app.models import Offer

    session = session_factory()
    try:
        now = datetime.now(timezone.utc)
        first = offer("POWER", "power-a37", 2989, checked_at=now)
        second = offer("POWER", "power-a37", 2500, checked_at=now + timedelta(minutes=1))
        old = offer("POWER", "power-a37", 1000, checked_at=now - timedelta(days=1))

        assert import_feed(session, "one.json", [first])["created"] == 1
        assert import_feed(session, "two.json", [second])["updated"] == 1
        assert import_feed(session, "old.json", [old])["skipped_older"] == 1
        persisted = session.scalar(select(Offer))
        assert persisted.price == 2500
    finally:
        session.close()


def test_dry_run_validates_without_creating_offers(session_factory):
    from sqlalchemy import func, select

    from app.feed_import import import_feed
    from app.models import Offer

    session = session_factory()
    try:
        report = import_feed(
            session,
            "dry-run.json",
            [offer("POWER", "power-a37", 2989)],
            dry_run=True,
        )
        assert report["status"] == "validated"
        assert report["dry_run"] is True
        assert session.scalar(select(func.count(Offer.id))) == 0
    finally:
        session.close()


def test_cart_checkout_creates_pending_order(client, session_factory):
    from app.feed_import import import_feed
    session = session_factory()
    try:
        row = offer("POWER", "power-a37", 2989)
        assert import_feed(session, "test.json", [row])["status"] == "succeeded"
    finally:
        session.close()

    cart_response = client.post("/api/v1/carts")
    assert cart_response.status_code == 201
    cart_id = cart_response.json()["cart_id"]
    added = client.post(
        f"/api/v1/carts/{cart_id}/items",
        json={"retailer": "POWER", "product_id": "power-a37", "quantity": 2},
    )
    assert added.status_code == 200
    assert added.json()["total"] == "5978.00"

    order = client.post(
        "/api/v1/orders",
        json={
            "cart_id": cart_id,
            "customer_name": "Test Customer",
            "email": "customer@example.com",
            "address_line1": "Test Street 1",
            "city": "Stockholm",
            "postal_code": "111 22",
            "country": "SE",
        },
    )
    assert order.status_code == 201
    assert order.json()["status"] == "pending_review"
    assert "No payment has been taken" in order.json()["message"]
    assert client.get(f"/api/v1/orders/{order.json()['order_id']}").json()["status"] == "pending_review"


def test_checkout_rejects_stale_offer(client, session_factory):
    from app.feed_import import import_feed

    session = session_factory()
    try:
        stale = offer(
            "POWER",
            "power-a37",
            2989,
            checked_at=datetime.now(timezone.utc) - timedelta(days=30),
        )
        assert import_feed(session, "stale.json", [stale])["status"] == "succeeded"
    finally:
        session.close()

    cart = client.post("/api/v1/carts").json()
    client.post(
        f"/api/v1/carts/{cart['cart_id']}/items",
        json={"retailer": "POWER", "product_id": "power-a37"},
    )
    order = client.post(
        "/api/v1/orders",
        json={
            "cart_id": cart["cart_id"],
            "customer_name": "Test Customer",
            "email": "customer@example.com",
            "address_line1": "Test Street 1",
            "city": "Stockholm",
            "postal_code": "111 22",
        },
    )
    assert order.status_code == 409
    assert "stale" in order.json()["detail"]
