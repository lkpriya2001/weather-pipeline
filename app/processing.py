"""
Transform the raw Open-Meteo 'hourly' payload (parallel arrays) into row
dicts ready for insertion, and provide the upsert routine.
"""
from datetime import datetime, date

from sqlalchemy.orm import Session

from app.config import HOURLY_PARAMS
from app.models import WeatherHourly


def transform_hourly_payload(
    raw: dict, venue_id: int, request_start: date, request_end: date
) -> list[dict]:
    """
    Open-Meteo returns hourly data as parallel arrays, e.g.:
        {"hourly": {"time": [...], "temperature_2m": [...], ...}}
    Zip them into one row per timestamp. Any parameter Open-Meteo didn't
    return for a given hour (occasionally happens near the edges of the
    archive) is stored as NULL rather than dropping the whole row, so
    "hours_fetched" always matches len(time).
    """
    hourly = raw["hourly"]
    timestamps = hourly["time"]

    rows = []
    for i, ts in enumerate(timestamps):
        row = {
            "venue_id": venue_id,
            "observation_time": datetime.fromisoformat(ts),
            "request_start_date": request_start,
            "request_end_date": request_end,
            "source": "open-meteo",
        }
        for param in HOURLY_PARAMS:
            series = hourly.get(param)
            row[param] = series[i] if series and i < len(series) else None
        rows.append(row)
    return rows


def upsert_weather_rows(db: Session, rows: list[dict]) -> tuple[int, int]:
    """
    Bulk upsert on (venue_id, observation_time). Re-fetching an overlapping
    date range is expected (e.g. re-running for a partially failed job) and
    should refresh values rather than duplicate or error.

    Returns (rows_inserted, rows_updated) counts.
    """
    if not rows:
        return 0, 0

    # Determine which keys already exist so we can report accurate
    # insert vs. update counts (upsert itself is a single statement).
    keys = [(r["venue_id"], r["observation_time"]) for r in rows]
    existing = db.query(WeatherHourly.venue_id, WeatherHourly.observation_time).filter(
        WeatherHourly.venue_id == rows[0]["venue_id"],
        WeatherHourly.observation_time.in_([r["observation_time"] for r in rows]),
    ).all()
    existing_set = set(existing)
    updated_count = sum(1 for k in keys if k in existing_set)
    inserted_count = len(rows) - updated_count

    # Production runs on Postgres (Cloud SQL); the SQLite branch exists so
    # the test suite can exercise this path with a fast, dependency-free
    # in-memory DB. Both dialects support ON CONFLICT ... DO UPDATE, just
    # via different SQLAlchemy insert() constructs.
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    else:
        from sqlalchemy.dialects.postgresql import insert as dialect_insert

    stmt = dialect_insert(WeatherHourly).values(rows)
    update_cols = {
        c.name: getattr(stmt.excluded, c.name)
        for c in WeatherHourly.__table__.columns
        if c.name not in ("id", "created_at")
    }
    stmt = stmt.on_conflict_do_update(
        index_elements=["venue_id", "observation_time"],
        set_=update_cols,
    )
    db.execute(stmt)
    db.commit()

    return inserted_count, updated_count
