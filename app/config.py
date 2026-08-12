"""
Runtime configuration, loaded from environment variables.

On Cloud Run these are set via `--set-env-vars` / `--set-secrets`
(see terraform/cloud_run.tf and cicd/cloudbuild.yaml).
"""
import os


class Settings:
    # --- Database ---
    # Local / docker-compose: a plain DATABASE_URL is used.
    # Cloud Run: DB_* vars are used together with the Cloud SQL connector
    # (INSTANCE_CONNECTION_NAME = "<project>:<region>:<instance>").
    DATABASE_URL: str | None = os.getenv("DATABASE_URL")
    INSTANCE_CONNECTION_NAME: str | None = os.getenv("INSTANCE_CONNECTION_NAME")
    DB_USER: str = os.getenv("DB_USER", "weather_app")
    DB_PASS: str = os.getenv("DB_PASS", "")
    DB_NAME: str = os.getenv("DB_NAME", "weather")

    # --- Open-Meteo ---
    OPEN_METEO_BASE_URL: str = os.getenv(
        "OPEN_METEO_BASE_URL",
        "https://historical-forecast-api.open-meteo.com/v1/forecast",
    )
    OPEN_METEO_TIMEOUT_SECONDS: float = float(os.getenv("OPEN_METEO_TIMEOUT_SECONDS", "20"))

    # --- Business rules ---
    # Open-Meteo's historical-forecast archive starts ~2022; keep this
    # configurable rather than hardcoded so it can be tuned without a
    # code change.
    MAX_DATE_RANGE_DAYS: int = int(os.getenv("MAX_DATE_RANGE_DAYS", "92"))


settings = Settings()

HOURLY_PARAMS = [
    "temperature_2m",
    "relative_humidity_2m",
    "dewpoint_2m",
    "apparent_temperature",
    "precipitation_probability",
    "precipitation",
    "rain",
    "showers",
    "snowfall",
    "snow_depth",
]
