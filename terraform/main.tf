terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
  # Recommended for team use — configure a GCS backend so state is shared
  # and CI/CD can plan/apply safely.
  # backend "gcs" {
  #   bucket = "REPLACE-ME-terraform-state"
  #   prefix = "weather-pipeline"
  # }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

resource "google_project_service" "apis" {
  for_each = toset([
    "run.googleapis.com",
    "sqladmin.googleapis.com",
    "secretmanager.googleapis.com",
    "artifactregistry.googleapis.com",
    "apigateway.googleapis.com",
    "servicecontrol.googleapis.com",
    "servicemanagement.googleapis.com",
    "cloudbuild.googleapis.com",
  ])
  service            = each.key
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "weather_repo" {
  location      = var.region
  repository_id = "weather-repo"
  format        = "DOCKER"
  depends_on    = [google_project_service.apis]
}
