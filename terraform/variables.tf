variable "project_id" {
  description = "ID du projet Google Cloud (visible dans la console, ex. project-xxxx)."
  type        = string
}

variable "region" {
  description = "Région du bucket et des datasets BigQuery (les deux doivent être dans la même région pour que BigQuery puisse charger les fichiers du bucket)."
  type        = string
  default     = "europe-west1"
}

variable "force_destroy" {
  description = "Si true, terraform destroy supprime aussi le contenu du bucket et des datasets (pratique pour un projet d'examen ; à mettre à false en production)."
  type        = bool
  default     = true
}
