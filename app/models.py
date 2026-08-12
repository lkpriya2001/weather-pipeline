"""
SQLAlchemy ORM models mirroring sql/01_create_tables.sql.

The Venue table is treated as pre-existing (per the assessment) — it is
declared here only so the app can read from it and validate venue_id.
"""
from sqlalchemy import (
    Column, Integer, String, Numeric, TIMESTAMP, Date, ForeignKey,
    UniqueConstraint, func,
)
from sqlalchemy.orm import relationship

from app.db import Base


class Venue(Base):
    __tablename__ = "venue"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    latitude = Column(Numeric(9, 6), nullable=False)
    longitude = Column(Numeric(9, 6), nullable=False)

    weather_records = relationship("WeatherHourly", back_populates="venue")


class WeatherHourly(Base):
    __tablename__ = "weather_hourly"

    id = Column(Integer, primary_key=True, autoincrement=True)
    venue_id = Column(Integer, ForeignKey("venue.id"), nullable=False)
    observation_time = Column(TIMESTAMP(timezone=True), nullable=False)

    temperature_2m = Column(Numeric(6, 2))
    relative_humidity_2m = Column(Numeric(5, 2))
    dewpoint_2m = Column(Numeric(6, 2))
    apparent_temperature = Column(Numeric(6, 2))
    precipitation_probability = Column(Numeric(5, 2))
    precipitation = Column(Numeric(7, 2))
    rain = Column(Numeric(7, 2))
    showers = Column(Numeric(7, 2))
    snowfall = Column(Numeric(7, 2))
    snow_depth = Column(Numeric(7, 2))

    source = Column(String, nullable=False, server_default="open-meteo")
    request_start_date = Column(Date, nullable=False)
    request_end_date = Column(Date, nullable=False)

    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    updated_at = Column(
        TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    venue = relationship("Venue", back_populates="weather_records")

    __table_args__ = (
        UniqueConstraint("venue_id", "observation_time", name="uq_weather_venue_time"),
    )
