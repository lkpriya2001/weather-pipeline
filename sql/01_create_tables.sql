-- ============================================================================
-- Venue table (pre-existing, per assessment brief).
-- Included here only so the full schema can be stood up from scratch for
-- local dev / demo purposes. In a real environment this table already
-- exists and this block is a no-op via IF NOT EXISTS.
-- ============================================================================
CREATE TABLE IF NOT EXISTS venue (
    id          INTEGER PRIMARY KEY,
    name        TEXT        NOT NULL,
    latitude    NUMERIC(9,6) NOT NULL CHECK (latitude  BETWEEN -90  AND 90),
    longitude   NUMERIC(9,6) NOT NULL CHECK (longitude BETWEEN -180 AND 180)
);

INSERT INTO venue (id, name, latitude, longitude) VALUES
    (1, 'Venue1', 52.52,   13.41),
    (2, 'Venue2', -30,     153.125),
    (3, 'Venue3', 44.4375, 26.125)
ON CONFLICT (id) DO NOTHING;

-- ============================================================================
-- Weather table: one row per venue per hour.
-- ============================================================================
CREATE TABLE IF NOT EXISTS weather_hourly (
    id                          SERIAL PRIMARY KEY,
    venue_id                    INTEGER NOT NULL REFERENCES venue(id),
    observation_time            TIMESTAMPTZ NOT NULL,

    temperature_2m              NUMERIC(6,2),   -- deg C
    relative_humidity_2m        NUMERIC(5,2),   -- %
    dewpoint_2m                 NUMERIC(6,2),   -- deg C
    apparent_temperature        NUMERIC(6,2),   -- deg C
    precipitation_probability   NUMERIC(5,2),   -- %
    precipitation               NUMERIC(7,2),   -- mm (rain + showers + snowfall water-equiv)
    rain                        NUMERIC(7,2),   -- mm
    showers                     NUMERIC(7,2),   -- mm
    snowfall                    NUMERIC(7,2),   -- cm
    snow_depth                  NUMERIC(7,2),   -- m

    source                      TEXT        NOT NULL DEFAULT 'open-meteo',
    request_start_date          DATE        NOT NULL,
    request_end_date            DATE        NOT NULL,

    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_weather_venue_time UNIQUE (venue_id, observation_time)
);

CREATE INDEX IF NOT EXISTS idx_weather_venue_time
    ON weather_hourly (venue_id, observation_time);

-- Keep updated_at current on upsert (belt-and-braces; the app also sets
-- these values explicitly in its upsert statement).
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_weather_hourly_updated_at ON weather_hourly;
CREATE TRIGGER trg_weather_hourly_updated_at
    BEFORE UPDATE ON weather_hourly
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
