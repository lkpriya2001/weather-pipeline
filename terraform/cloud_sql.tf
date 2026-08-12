resource "google_sql_database_instance" "weather_db" {
  name             = "weather-db-${var.environment}"
  database_version = "POSTGRES_15"
  region           = var.region
  depends_on       = [google_project_service.apis]

  settings {
    tier              = "db-f1-micro" # right-size for prod; fine for this exercise
    availability_type = "ZONAL"
    backup_configuration {
      enabled    = true
      start_time = "03:00"
    }
    ip_configuration {
      ipv4_enabled = false
      # Cloud Run connects via the Cloud SQL Auth Proxy / connector using
      # private services access — no public IP needed.
      private_network = null # set to a VPC self_link if using private IP
    }
  }

  deletion_protection = true
}

resource "google_sql_database" "weather" {
  name     = "weather"
  instance = google_sql_database_instance.weather_db.name
}

resource "google_sql_user" "weather_app" {
  name     = "weather_app"
  instance = google_sql_database_instance.weather_db.name
  password = var.db_password
}

resource "google_secret_manager_secret" "db_password" {
  secret_id = "weather-db-password-${var.environment}"
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "db_password" {
  secret      = google_secret_manager_secret.db_password.id
  secret_data = var.db_password
}
