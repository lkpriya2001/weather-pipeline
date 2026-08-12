resource "google_service_account" "weather_api" {
  account_id   = "weather-api-${var.environment}"
  display_name = "Weather Pipeline API runtime SA"
}

resource "google_project_iam_member" "cloudsql_client" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.weather_api.email}"
}

resource "google_secret_manager_secret_iam_member" "secret_access" {
  secret_id = google_secret_manager_secret.db_password.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.weather_api.email}"
}

resource "google_cloud_run_v2_service" "weather_api" {
  name     = "weather-api-${var.environment}"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL" # tighten to INTERNAL_AND_CLOUD_LOAD_BALANCING once API Gateway fronts it

  template {
    service_account = google_service_account.weather_api.email

    containers {
      image = var.container_image

      env {
        name  = "INSTANCE_CONNECTION_NAME"
        value = google_sql_database_instance.weather_db.connection_name
      }
      env {
        name  = "DB_USER"
        value = google_sql_user.weather_app.name
      }
      env {
        name  = "DB_NAME"
        value = google_sql_database.weather.name
      }
      env {
        name = "DB_PASS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.db_password.secret_id
            version = "latest"
          }
        }
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }

      startup_probe {
        http_get {
          path = "/healthz"
        }
        initial_delay_seconds = 5
        period_seconds         = 5
      }
    }

    scaling {
      min_instance_count = 0
      max_instance_count = 5
    }
  }

  depends_on = [google_project_service.apis]
}

# Allow public invocation. In production, prefer fronting this with API
# Gateway (below) and restricting this to the gateway's SA only.
resource "google_cloud_run_v2_service_iam_member" "invoker" {
  name     = google_cloud_run_v2_service.weather_api.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

output "cloud_run_url" {
  value = google_cloud_run_v2_service.weather_api.uri
}
