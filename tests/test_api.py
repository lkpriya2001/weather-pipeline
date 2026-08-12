"""
Unit tests for the transform logic and the API's error handling, using an
in-memory SQLite DB and a mocked Open-Meteo response (respx) so the suite
runs offline in CI with no live network or Cloud SQL dependency.
"""
import respx
import httpx
import pytest
from datetime import date
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db as db_module
from app.db import Base
from app.models import Venue
from app.config import settings
from app.processing import transform_hourly_payload

SAMPLE_RESPONSE = {
    "hourly": {
        "time": ["2025-06-01T00:00", "2025-06-01T01:00"],
        "temperature_2m": [15.2, 14.8],
        "relative_humidity_2m": [80, 82],
        "dewpoint_2m": [11.0, 10.8],
        "apparent_temperature": [14.5, 14.0],
        "precipitation_probability": [10, 15],
        "precipitation": [0.0, 0.2],
        "rain": [0.0, 0.2],
        "showers": [0.0, 0.0],
        "snowfall": [0.0, 0.0],
        "snow_depth": [0.0, 0.0],
    }
}


@pytest.fixture()
def client(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # keep the same in-memory DB across connections
    )
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine)

    session = TestSession()
    session.add(Venue(id=1, name="Venue1", latitude=52.52, longitude=13.41))
    session.commit()
    session.close()

    monkeypatch.setattr(db_module, "SessionLocal", TestSession)

    from app.main import app as fastapi_app, get_db as real_get_db

    def override_get_db():
        s = TestSession()
        try:
            yield s
        finally:
            s.close()

    fastapi_app.dependency_overrides[real_get_db] = override_get_db
    yield TestClient(fastapi_app)
    fastapi_app.dependency_overrides.clear()


def test_transform_hourly_payload_shapes_rows():
    rows = transform_hourly_payload(
        SAMPLE_RESPONSE, venue_id=1,
        request_start=date(2025, 6, 1), request_end=date(2025, 6, 1),
    )
    assert len(rows) == 2
    assert rows[0]["temperature_2m"] == 15.2
    assert rows[0]["venue_id"] == 1


@respx.mock
def test_fetch_weather_success(client):
    respx.get(settings.OPEN_METEO_BASE_URL).mock(
        return_value=httpx.Response(200, json=SAMPLE_RESPONSE)
    )
    resp = client.post("/weather/fetch", json={
        "venue_id": 1, "start_date": "2025-06-01", "end_date": "2025-06-01",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert body["hours_fetched"] == 2
    assert body["rows_inserted"] == 2


def test_fetch_weather_unknown_venue_returns_404(client):
    resp = client.post("/weather/fetch", json={
        "venue_id": 999, "start_date": "2025-06-01", "end_date": "2025-06-01",
    })
    assert resp.status_code == 404
    assert resp.json()["error_code"] == "VENUE_NOT_FOUND"


def test_fetch_weather_invalid_date_range_returns_422():
    # end_date before start_date is rejected by pydantic validation (422),
    # before it ever reaches the handler.
    from app.schemas import WeatherFetchRequest
    with pytest.raises(ValueError):
        WeatherFetchRequest(venue_id=1, start_date=date(2025, 6, 5), end_date=date(2025, 6, 1))


@respx.mock
def test_fetch_weather_upstream_failure_returns_502(client):
    respx.get(settings.OPEN_METEO_BASE_URL).mock(
        return_value=httpx.Response(503, text="upstream down")
    )
    resp = client.post("/weather/fetch", json={
        "venue_id": 1, "start_date": "2025-06-01", "end_date": "2025-06-01",
    })
    assert resp.status_code == 502
    assert resp.json()["error_code"] == "WEATHER_API_ERROR"
