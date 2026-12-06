# Repository guidance

LowestPriceSweden is a static `index.html` frontend with a FastAPI backend, manual product-feed imports, and Terraform-managed GCP infrastructure. See `README.md` for setup and data/API details.

- Use the `lowestprice-project` skill for nontrivial frontend, backend, feed, or deployment work. For screenshot-reference design changes, follow the existing `CLAUDE.md`.
- Make focused changes and validate the affected area. Backend tests: `python -m pytest -q` from the repository root. Terraform checks are defined in `.github/workflows/terraform-validate.yml`.
- Never commit secrets, Terraform state/plans, `terraform.tfvars`, or `backend.hcl`. Do not apply production Terraform or change GCP resources without explicit user authorization; show and review the plan first.
- The MVP imports authorized feeds manually and creates pending order requests; it does not scrape retailers, take payments, or arrange fulfillment.
