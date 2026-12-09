# Infrastructure Google Cloud du projet « Prix alimentaires et climat en RDC ».
#
# Crée :
#   - l'activation des services Google nécessaires (Cloud Storage, BigQuery) ;
#   - le Data Lake : un bucket Google Cloud Storage (couche Bronze, Parquet) ;
#   - le Data Warehouse : deux datasets BigQuery
#       raw       : tables brutes chargées depuis le bucket ;
#       analytics : modèles dbt (staging, faits, dimensions).
#
# Les identifiants ne sont jamais écrits ici : Terraform utilise ceux de
# « gcloud auth application-default login ».

terraform {
  required_version = ">= 1.5"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 6.0, < 8.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

locals {
  # Le nom d'un bucket doit être unique dans tout Google Cloud :
  # l'ID du projet, lui-même unique, sert de préfixe.
  bucket_name = "${var.project_id}-datalake"

  labels = {
    projet   = "agri-prix-climat-rdc"
    secteur  = "agriculture"
    gere_par = "terraform"
  }
}

# --- Services Google ---------------------------------------------------------

resource "google_project_service" "services" {
  for_each = toset([
    "storage.googleapis.com",
    "bigquery.googleapis.com",
  ])

  service = each.value

  # Ne pas couper le service au « terraform destroy » : d'autres ressources
  # du projet pourraient en dépendre.
  disable_on_destroy = false
}

# --- Couche 3 : Data Lake (Google Cloud Storage) ----------------------------

resource "google_storage_bucket" "datalake" {
  name          = local.bucket_name
  location      = var.region
  storage_class = "STANDARD"
  labels        = local.labels

  # Accès uniquement par les droits IAM du projet, jamais public.
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Permet à « terraform destroy » de supprimer le bucket même s'il contient
  # des fichiers (déploiement reproductible de bout en bout).
  force_destroy = var.force_destroy

  depends_on = [google_project_service.services]
}

# --- Couche 4 : Data Warehouse (BigQuery) -----------------------------------

resource "google_bigquery_dataset" "raw" {
  dataset_id    = "raw"
  friendly_name = "Données brutes"
  description   = "Tables brutes chargées depuis le Data Lake (prix Banque mondiale, météo NASA POWER)."
  location      = var.region
  labels        = local.labels

  delete_contents_on_destroy = var.force_destroy

  depends_on = [google_project_service.services]
}

resource "google_bigquery_dataset" "analytics" {
  dataset_id    = "analytics"
  friendly_name = "Modèles analytiques"
  description   = "Modèles dbt : staging, tables de faits et de dimensions (schéma en étoile)."
  location      = var.region
  labels        = local.labels

  delete_contents_on_destroy = var.force_destroy

  depends_on = [google_project_service.services]
}
