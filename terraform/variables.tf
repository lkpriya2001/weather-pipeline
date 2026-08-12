variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region"
  type        = string
  default     = "us-central1"
}

variable "db_password" {
  description = "Password for the weather_app Cloud SQL user (store in tfvars or CI secret, not in source)"
  type        = string
  sensitive   = true
}

variable "container_image" {
  description = "Fully-qualified image, e.g. us-central1-docker.pkg.dev/PROJECT/weather-repo/weather-api:latest"
  type        = string
}

variable "environment" {
  type    = string
  default = "dev"
}
