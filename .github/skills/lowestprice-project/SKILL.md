---
name: lowestprice-project
description: Use when changing or extending the LowestPriceSweden frontend, FastAPI API, manual product feeds, Terraform infrastructure, or GitHub Actions deployment.
---

# LowestPriceSweden project workflow

Use only the sections relevant to the requested change. Read targeted files first; use `README.md` as the source of truth for setup, feed format, endpoints, and deployment values.

## Project map

- `index.html`: static frontend; `scripts/configure_site.py` injects the API HTTPS origin during Pages deployment.
- `backend/app/`: FastAPI endpoints, models, schemas, database configuration, and manual feed importer.
- `backend/migrations/` and `backend/tests/`: schema migrations and API/feed tests.
- `infra/bootstrap/`: remote Terraform-state bucket and Terraform automation identity.
- `infra/terraform/`: production GCP foundation and outputs.
- `.github/workflows/`: validation, Pages/API deployment, and manually triggered Terraform apply.
- `CLAUDE.md`: existing screenshot/reference-based visual matching instructions. Follow it when the task includes a visual reference; don't repeat its full workflow here.

## Frontend

- Preserve the existing single-page design and behavior unless the request calls for a change.
- Keep the API endpoint configurable through the `__API_BASE_URL__` placeholder; don't hardcode a production URL.
- For screenshot-based work, follow `CLAUDE.md`, compare rendered screenshots, and don't add content absent from the reference.
- The Pages workflow deploys only when the `API_BASE_URL` repository variable is configured.

## Backend and product feeds

- Use the existing FastAPI, SQLAlchemy, Pydantic, and Alembic patterns in `backend/app/`.
- Run backend tests from the repository root with `python -m pytest -q`.
- A feed row is a retailer offer. Group the same exact product/variant by string GTIN; keep `productId` stable per retailer and use plain HTTPS URLs and timezone-aware `checkedAt`.
- The importer defaults to validation/dry-run. Use `--commit` only when explicitly intending to write offers. Do not add scraping or scheduled retailer fetching unless separately requested and authorized.
- Order submission creates a pending request only. Never imply that payment was taken or retailer fulfillment arranged.

## Terraform and deployment

- Terraform has separate bootstrap and production roots. Don't confuse bootstrap setup with provisioning the production stack.
- Production Terraform provisions billable infrastructure, including Cloud SQL; no budget alert is provisioned, so costs must be monitored in Google Cloud Billing.
- Before any production apply or GCP mutation, get explicit user authorization, create and review a plan, and clearly surface expected changes and costs. Never commit or request secrets, state, saved plans, `terraform.tfvars`, or `backend.hcl`.
- GitHub Actions uses Workload Identity Federation. The API workflow builds/pushes the image, runs migrations, and deploys Cloud Run; the Pages workflow deploys the static site. Terraform apply is manually triggered.
- Terraform validation commands are maintained in `.github/workflows/terraform-validate.yml`; use those checks rather than inventing a separate validation process.

## Working style

Make surgical changes, preserve existing behavior, and add tests only for changed behavior. Run the smallest relevant test or validation command and report what ran. Avoid broad repository reads when the relevant files are known.
