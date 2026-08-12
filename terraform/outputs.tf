output "artifact_registry_repo" {
  value = google_artifact_registry_repository.weather_repo.name
}

output "cloud_sql_connection_name" {
  value = google_sql_database_instance.weather_db.connection_name
}
