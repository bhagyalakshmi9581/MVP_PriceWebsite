variable "project_id" {
  description = "The single GCP project used for production."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,61}[a-z0-9]$", var.project_id))
    error_message = "project_id must be a valid GCP project ID."
  }
}

variable "region" {
  description = "GCP region for Cloud Run, Cloud SQL, GCS, and Artifact Registry."
  type        = string
  default     = "europe-north1"
}

variable "github_repository" {
  description = "GitHub owner/repository allowed to deploy from its prod branch."
  type        = string
  default     = "bhagyalakshmi9581/MVP_PriceWebsite"
}

variable "database_tier" {
  description = "Cloud SQL machine tier. Review current regional pricing before apply."
  type        = string
  default     = "db-perf-optimized-N-2"
}

variable "labels" {
  description = "Labels applied to supported GCP resources."
  type        = map(string)
  default = {
    application = "lowest-price-sweden"
    environment = "production"
    managed-by  = "terraform"
  }
}
