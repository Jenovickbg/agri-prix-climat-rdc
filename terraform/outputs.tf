output "bucket_name" {
  description = "Nom du bucket du Data Lake (à reporter dans GCS_BUCKET du fichier .env)."
  value       = google_storage_bucket.datalake.name
}

output "bucket_url" {
  description = "Adresse gs:// du Data Lake."
  value       = google_storage_bucket.datalake.url
}

output "bigquery_dataset_raw" {
  description = "Dataset des tables brutes."
  value       = google_bigquery_dataset.raw.dataset_id
}

output "bigquery_dataset_analytics" {
  description = "Dataset des modèles dbt."
  value       = google_bigquery_dataset.analytics.dataset_id
}

output "region" {
  description = "Région utilisée pour le bucket et les datasets."
  value       = var.region
}
