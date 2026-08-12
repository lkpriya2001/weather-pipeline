"""
FastAPI application entrypoint.

Exposes:
  POST /weather/fetch  - fetch + save hourly weather for a venue & date range
  GET  /healthz        - liveness/readiness probe for Cloud Run
"""
import logging
from datetime import date, timedelta

from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Venue
from app.schemas import WeatherFetchRequest, WeatherFetchResponse, ErrorResponse
from app.weather_client import fetch_hourly_weather, WeatherAPIError
from app.processing import transform_hourly_payload, upsert_weather_rows

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("weather-api")

app = FastAPI(
    title="Venue Weather Pipeline API",
    version="1.0.0",
    description="Fetches historical/forecast hourly weather for a venue "
    "from Open-Meteo and persists it for downstream/frontend use.",
)


def _error(status_code: int, error_code: str, message: str) -> JSONResponse:
    logger.warning("error_code=%s message=%s", error_code, message)
    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(error_code=error_code, message=message).model_dump(mode="json"),
    )


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post(
    "/weather/fetch",
    response_model=WeatherFetchResponse,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def fetch_weather(payload: WeatherFetchRequest, db: Session = Depends(get_db)):
    # --- 1. Validate business rules beyond basic type/shape checks ---
    today = date.today()
    if payload.end_date > today + timedelta(days=16):
        return _error(
            400, "DATE_OUT_OF_RANGE",
            "end_date is too far in the future for the historical-forecast API "
            "(max ~16 days ahead).",
        )
    span_days = (payload.end_date - payload.start_date).days + 1
    if span_days > settings.MAX_DATE_RANGE_DAYS:
        return _error(
            400, "DATE_RANGE_TOO_LARGE",
            f"Date range spans {span_days} days; max allowed is "
            f"{settings.MAX_DATE_RANGE_DAYS}.",
        )

    # --- 2. Look up venue ---
    venue = db.get(Venue, payload.venue_id)
    if venue is None:
        return _error(404, "VENUE_NOT_FOUND", f"No venue with id={payload.venue_id}.")

    # --- 3. Call external API ---
    try:
        raw = fetch_hourly_weather(
            latitude=float(venue.latitude),
            longitude=float(venue.longitude),
            start_date=payload.start_date.isoformat(),
            end_date=payload.end_date.isoformat(),
        )
    except WeatherAPIError as exc:
        return _error(502, "WEATHER_API_ERROR", str(exc))

    # --- 4. Transform ---
    try:
        rows = transform_hourly_payload(
            raw, venue_id=venue.id,
            request_start=payload.start_date, request_end=payload.end_date,
        )
    except (KeyError, ValueError, TypeError) as exc:
        return _error(502, "WEATHER_API_MALFORMED", f"Could not parse Open-Meteo response: {exc}")

    if not rows:
        return _error(502, "NO_DATA_RETURNED", "Open-Meteo returned no hourly records for this range.")

    # --- 5. Persist ---
    try:
        inserted, updated = upsert_weather_rows(db, rows)
    except Exception as exc:  # noqa: BLE001 - translate any DB failure to a clean 500
        db.rollback()
        logger.exception("DB write failed")
        return _error(500, "DB_WRITE_FAILED", "Weather data could not be saved to the database.")

    return WeatherFetchResponse(
        venue_id=venue.id,
        venue_name=venue.name,
        start_date=payload.start_date,
        end_date=payload.end_date,
        hours_fetched=len(rows),
        rows_inserted=inserted,
        rows_updated=updated,
    )
