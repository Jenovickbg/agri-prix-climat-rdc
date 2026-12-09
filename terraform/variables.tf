variable "project_id" {
  description = "ID du projet Google Cloud (visible dans la console, ex. project-xxxx)."
  type        = string
}

variable "region" {
  description = <<-EOT
    Région du bucket et des datasets BigQuery. Les deux doivent être dans la
    même région pour que BigQuery puisse charger les fichiers du bucket.
  EOT
  type        = string
  default     = "europe-west1"
}

variable "force_destroy" {
  description = <<-EOT
    Si true, « terraform destroy » supprime aussi le contenu du bucket et des
    datasets. Pratique pour un projet d'examen ; à mettre à false en production.
  EOT
  type        = bool
  default     = true
}
