output "project_id" {
  value = var.project_id
}

output "region" {
  value = var.region
}

output "vpc_network_name" {
  value = google_compute_network.main.name
}

output "vpc_subnet_name" {
  value = google_compute_subnetwork.main.name
}

output "artifact_registry_repository" {
  value = google_artifact_registry_repository.api.repository_id
}

output "artifact_registry_image_prefix" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.api.repository_id}"
}

output "cloud_sql_instance_connection_name" {
  value = google_sql_database_instance.catalog.connection_name
}

output "feed_staging_bucket" {
  value = google_storage_bucket.feed_staging.name
}

output "database_url_secret" {
  value = google_secret_manager_secret.database_url.secret_id
}

output "workload_identity_provider" {
  value = google_iam_workload_identity_pool_provider.github.name
}

output "github_deployer_service_account" {
  value = google_service_account.github_deployer.email
}

output "github_terraform_service_account" {
  value = data.google_service_account.github_terraform.email
}

output "api_workload_service_account" {
  value = google_service_account.api.email
}

output "feed_importer_workload_service_account" {
  value = google_service_account.feed_importer.email
}
