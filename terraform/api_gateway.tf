# API Gateway fronting Cloud Run using the checked-in OpenAPI spec.
# This is what makes ../openapi.yaml the authoritative, enforced contract
# (request validation, quotas, API keys) rather than just documentation.

resource "google_api_gateway_api" "weather_api_gw" {
  provider = google
  api_id   = "weather-api-${var.environment}"
}

resource "google_api_gateway_api_config" "weather_api_config" {
  provider      = google
  api           = google_api_gateway_api.weather_api_gw.api_id
  api_config_id = "weather-api-cfg-${formatdate("YYYYMMDDhhmmss", timestamp())}"

  openapi_documents {
    document {
      path     = "openapi.yaml"
      contents = base64encode(templatefile("${path.module}/../openapi.yaml", {}))
    }
  }

  gateway_config {
    backend_config {
      google_service_account = google_service_account.weather_api.email
    }
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "google_api_gateway_gateway" "weather_gateway" {
  provider   = google
  api_config = google_api_gateway_api_config.weather_api_config.id
  gateway_id = "weather-gw-${var.environment}"
  region     = var.region
}

output "api_gateway_url" {
  value = "https://${google_api_gateway_gateway.weather_gateway.default_hostname}"
}
