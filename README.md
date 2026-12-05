# LowestPriceSweden.se

MVP price comparison using manually supplied retailer feeds. Offers with the
same GTIN are grouped together and sorted by the lowest in-stock price. The
site does not scrape retailers, take payment, or arrange delivery.

## Run locally

Requirements: Python 3.13 or newer.

In PowerShell, install backend dependencies, migrate the local SQLite database,
and start the API:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second PowerShell window, from the repository root, serve the frontend:

```powershell
python -m http.server 5500
```

Open <http://127.0.0.1:5500>. The local frontend uses the API at
`http://127.0.0.1:8000`. Interactive API documentation is at
<http://127.0.0.1:8000/docs>.

## Product feed

Each JSON array item is one retailer offer. Use the same string `gtin` for the
exact same product and variant across retailers. Give each offer its retailer's
own `productId`, `productUrl`, price, availability, and source `checkedAt`.
URLs must be plain HTTPS URLs, not Markdown links.

Example:

```json
[
  {
    "productId": "samsung-galaxy-a37-5g-128gb-awesome-charcoal",
    "productName": "Samsung Galaxy A37 5G 128 GB, Awesome Charcoal",
    "gtin": "8806099035273",
    "retailer": "POWER",
    "price": 2989,
    "currency": "SEK",
    "availability": "https://schema.org/InStock",
    "productUrl": "https://www.power.se/mobil-och-foto/mobiltelefoner/samsung-galaxy-a37-5g-128-gb-awesome-charcoal/p-4251471/",
    "checkedAt": "2026-12-05T19:47:37.765Z"
  }
]
```

For a comparison demo, include a second offer for the same GTIN from another
retailer. Its retailer, retailer-specific product ID and product URL, price,
availability, and observation timestamp should describe that other offer.

Save the array to a UTF-8 JSON file. From `backend`, validate it first (dry run
is the safe default), then explicitly import it:

```powershell
python -m app.import_feed --source .\feed.json
python -m app.import_feed --source .\feed.json --commit
```

The importer rejects the entire feed if any row is invalid or if the feed
contains duplicate `(retailer, productId)` pairs. It validates GTIN check
digits, HTTPS product/image URLs, Schema.org availability URLs, SEK currency,
and timezone-aware `checkedAt` values. Re-imports update offers only when the
incoming observation is not older than the stored one.

Optional fields are `productDescription`, `imageUrl`, and `shippingPrice`.
`checkedAt` is the retailer observation time; the backend records its own
`importedAt`. The checkout subtotal excludes shipping.

## API

- `GET /api/v1/healthz`: health check.
- `GET /api/v1/catalog/summary`: imported product/offer counts and last import.
- `GET /api/v1/products?q=...`: search products grouped by GTIN.
- `GET /api/v1/products/{gtin}`: product and retailer offers, sorted with
  available lower-priced offers first.
- `POST /api/v1/carts`, `GET /api/v1/carts/{cart_id}`, and cart item
  `POST`/`PATCH`/`DELETE` routes: guest cart operations.
- `POST /api/v1/orders`: validate the cart and create a `pending_review` order
  request. It does not charge the customer or arrange retailer fulfillment.
- `GET /api/v1/orders/{order_id}`: return the request status and subtotal.

Checkout rejects empty carts, out-of-stock offers, and offers older than
`OFFER_MAX_AGE_HOURS` (default 168). The API stores contact and delivery details;
use synthetic data for local/testing and provide an appropriate privacy notice
and retention process before collecting real customer details.

## Tests

From the repository root:

```powershell
python -m pip install -r backend\requirements-dev.txt
python -m pytest -q
```

GitHub Actions runs the HTML check and backend tests on `dev`, `test`, and
`prod` pushes and pull requests.

## GCP production deployment

The MVP uses GitHub Pages for the static frontend and Cloud Run for the
public API. Cloud Run provides an HTTPS `run.app` URL, so no custom domain is
required and browsers can securely call the API from GitHub Pages. Terraform
also provisions private-IP Cloud SQL for PostgreSQL, VPC networking,
Artifact Registry, Secret Manager, a feed-staging bucket, Workload Identity
Federation, and a monthly billing budget alert. Cloud Run scales to zero; Cloud
SQL and other infrastructure can still incur ongoing charges. The `$100`
budget is an alert threshold, not a spending cap. The default Cloud SQL tier is
`db-custom-1-3840`; review regional prices and choose a supported tier before
applying.

### Prepare and bootstrap in Cloud Shell

Push this implementation to the `feature/update-search` branch, but do not
merge it to `prod` yet. Bootstrap and apply the infrastructure from that branch
first; after adding the repository variables below, merge through the protected
branch process. Open Cloud Shell, select the project, and clone the branch
containing these changes:

```bash
gcloud config set project mvp-lowprise-project
git clone --branch feature/update-search https://github.com/bhagyalakshmi9581/MVP_PriceWebsite.git
cd MVP_PriceWebsite
```

If that branch has a different name after you push it, replace
`feature/update-search`. Authenticate Terraform with your Cloud Shell account
if it asks for Application Default Credentials. Bootstrap creates a private,
versioned Terraform state bucket and the automation service account:

```bash
terraform -chdir=infra/bootstrap init
terraform -chdir=infra/bootstrap apply \
  -var="project_id=mvp-lowprise-project" \
  -var="billing_account_id=YOUR_BILLING_ACCOUNT_ID"
```

The bootstrap state remains local in Cloud Shell; retain and protect it. The
billing account ID is the value you supplied in this chat. Create the production
backend configuration and variables file (replace the billing account
placeholder with that value):

```bash
cat > infra/terraform/backend.hcl <<'EOF'
bucket = "mvp-lowprise-project-lowestprice-tfstate"
prefix = "lowestprice/production"
EOF

cat > infra/terraform/terraform.tfvars <<'EOF'
project_id         = "mvp-lowprise-project"
region             = "europe-north1"
github_repository  = "bhagyalakshmi9581/MVP_PriceWebsite"
billing_account_id = "YOUR_BILLING_ACCOUNT_ID"
monthly_budget_usd = 100
database_tier      = "db-custom-1-3840"
EOF
```

Review the plan and expected costs before applying. The apply creates billable
resources in the project:

```bash
terraform -chdir=infra/terraform init -backend-config=backend.hcl
terraform -chdir=infra/terraform plan -var-file=terraform.tfvars
terraform -chdir=infra/terraform apply -var-file=terraform.tfvars
```

Never commit `terraform.tfvars`, backend configuration, Terraform state, plans,
secrets, or credentials.

### Configure GitHub Actions and deploy

After Terraform finishes, add these **repository variables** under
**Settings → Secrets and variables → Actions → Variables**. Use
`terraform -chdir=infra/terraform output -raw OUTPUT_NAME` in Cloud Shell for
the output values.

| Variable | Terraform output or value |
| --- | --- |
| `GCP_PROJECT_ID` | `mvp-lowprise-project` |
| `GCP_REGION` | `europe-north1` |
| `DEPLOY_WIF_PROVIDER` | `workload_identity_provider` |
| `DEPLOY_SERVICE_ACCOUNT` | `github_deployer_service_account` |
| `TERRAFORM_WIF_PROVIDER` | `workload_identity_provider` |
| `TERRAFORM_SERVICE_ACCOUNT` | `github_terraform_service_account` |
| `API_WORKLOAD_SERVICE_ACCOUNT` | `api_workload_service_account` |
| `FEED_IMPORTER_WORKLOAD_SERVICE_ACCOUNT` | `feed_importer_workload_service_account` |
| `CLOUD_SQL_INSTANCE_CONNECTION_NAME` | `cloud_sql_instance_connection_name` |
| `GCP_VPC_NETWORK` | `vpc_network_name` |
| `GCP_VPC_SUBNET` | `vpc_subnet_name` |
| `ARTIFACT_REGISTRY_REPOSITORY` | `artifact_registry_repository` |
| `GCP_BILLING_ACCOUNT_ID` | Your billing account ID |
| `MONTHLY_BUDGET_USD` | `100` |
| `CLOUD_SQL_TIER` | `db-custom-1-3840` or the tier you chose |
| `FRONTEND_ORIGIN` | `https://bhagyalakshmi9581.github.io` |

Protect the GitHub `production` environment and set GitHub Pages to use
**GitHub Actions**. Merge the changes to `prod` after the variables are
configured. The API workflow tests the backend, builds and pushes the image,
runs migrations as a Cloud Run Job, and deploys the public Cloud Run service.
Get its HTTPS URL with:

```bash
gcloud run services describe lowestprice-api \
  --region=europe-north1 \
  --project=mvp-lowprise-project \
  --format='value(status.url)'
```

Add that URL (for example `https://lowestprice-api-....europe-north1.run.app`)
as the repository variable `API_BASE_URL`, then run the **Deploy to GitHub
Pages** workflow from the `prod` branch. The frontend build inserts this HTTPS
URL into the site.

Terraform changes can later be applied through the manually triggered
**Apply production Terraform** workflow on `prod`; set `confirm_apply` only
after reviewing the plan and expected charges.

### Import a feed in Cloud Run

Upload the JSON feed to the private staging bucket:

```bash
gcloud storage cp feed.json gs://mvp-lowprise-project-lowestprice-feed/feed.json
```

Deploy and execute an import job using the dedicated importer identity. The
default is dry-run; replace `--dry-run` with `--commit` only when you intend to
write the feed to the catalog:

```bash
IMAGE="$(terraform -chdir=infra/terraform output -raw artifact_registry_image_prefix)/api:YOUR_IMAGE_TAG"
SQL_INSTANCE="$(terraform -chdir=infra/terraform output -raw cloud_sql_instance_connection_name)"
NETWORK="$(terraform -chdir=infra/terraform output -raw vpc_network_name)"
SUBNET="$(terraform -chdir=infra/terraform output -raw vpc_subnet_name)"
IMPORTER="$(terraform -chdir=infra/terraform output -raw feed_importer_workload_service_account)"

gcloud run jobs deploy lowestprice-feed-import \
  --image="$IMAGE" \
  --region=europe-north1 \
  --project=mvp-lowprise-project \
  --service-account="$IMPORTER" \
  --command=python \
  --args="-m,app.import_feed,--source=gs://mvp-lowprise-project-lowestprice-feed/feed.json,--dry-run" \
  --set-secrets=DATABASE_URL=lowestprice-database-url:latest \
  --set-cloudsql-instances="$SQL_INSTANCE" \
  --network="$NETWORK" \
  --subnet="$SUBNET" \
  --vpc-egress=private-ranges-only \
  --max-retries=0
gcloud run jobs execute lowestprice-feed-import \
  --region=europe-north1 \
  --project=mvp-lowprise-project \
  --wait
```
