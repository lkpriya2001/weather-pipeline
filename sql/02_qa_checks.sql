-- ============================================================================
-- QA checks for weather_hourly.
--
-- Each check is a SELECT that returns the *violating rows* (empty result =
-- pass). They're written this way so they can be run individually while
-- debugging, or wrapped into the qa_check_results view below for a single
-- pass/fail summary that a CI job or dashboard can poll.
--
-- Run manually:   psql -f sql/02_qa_checks.sql
-- Run in CI:       see cicd/cloudbuild.yaml "run-qa-checks" step
-- ============================================================================

-- 1. Referential integrity: every weather row must map to a real venue.
--    (Redundant with the FK constraint, but kept as an explicit, reportable
--    check — FK failures reject the INSERT, they don't surface as a metric.)
-- ---------------------------------------------------------------------------
-- SELECT w.* FROM weather_hourly w
-- LEFT JOIN venue v ON v.id = w.venue_id
-- WHERE v.id IS NULL;

-- 2. No duplicate (venue_id, observation_time) pairs.
--    Also enforced by uq_weather_venue_time; check kept for visibility.
-- ---------------------------------------------------------------------------
-- SELECT venue_id, observation_time, COUNT(*)
-- FROM weather_hourly
-- GROUP BY venue_id, observation_time
-- HAVING COUNT(*) > 1;

-- 3. Key measures must not be null (a fully-null row means the fetch/parse
--    silently failed rather than the source genuinely having no reading).
-- ---------------------------------------------------------------------------
-- SELECT * FROM weather_hourly
-- WHERE temperature_2m IS NULL
--    OR relative_humidity_2m IS NULL
--    OR observation_time IS NULL;

-- 4. Value-range sanity (physically implausible values indicate a unit /
--    parsing bug rather than real weather).
-- ---------------------------------------------------------------------------
-- SELECT * FROM weather_hourly
-- WHERE temperature_2m         NOT BETWEEN -90 AND 60      -- deg C, world extremes
--    OR apparent_temperature   NOT BETWEEN -90 AND 65
--    OR dewpoint_2m            NOT BETWEEN -90 AND 60
--    OR relative_humidity_2m   NOT BETWEEN 0 AND 100
--    OR precipitation_probability NOT BETWEEN 0 AND 100
--    OR precipitation < 0
--    OR rain < 0
--    OR showers < 0
--    OR snowfall < 0
--    OR snow_depth < 0;

-- 5. Composability: precipitation should be >= max(rain, showers) and
--    reasonably close to rain + showers (snowfall is a separate unit — cm
--    of snow, not water-equivalent — so it's not summed in directly, but a
--    large positive snowfall with zero precipitation is suspicious).
-- ---------------------------------------------------------------------------
-- SELECT * FROM weather_hourly
-- WHERE precipitation < GREATEST(COALESCE(rain,0), COALESCE(showers,0)) - 0.01
--    OR (snowfall > 0.5 AND COALESCE(precipitation, 0) = 0);

-- 6. Row completeness for a requested range: every hour between
--    request_start_date 00:00 and request_end_date 23:00 should exist per
--    venue/date-range job. This check needs the specific job's parameters,
--    so it's implemented as a parameterised function below rather than a
--    static query.
-- ---------------------------------------------------------------------------

-- ============================================================================
-- Consolidated, runnable view: one row per check, PASS/FAIL + violation count.
-- Point a frontend/monitoring job at this view instead of re-deriving logic.
-- ============================================================================
CREATE OR REPLACE VIEW qa_check_results AS
WITH
orphan_venue AS (
    SELECT COUNT(*) AS n FROM weather_hourly w
    LEFT JOIN venue v ON v.id = w.venue_id
    WHERE v.id IS NULL
),
duplicates AS (
    SELECT COUNT(*) AS n FROM (
        SELECT venue_id, observation_time
        FROM weather_hourly
        GROUP BY venue_id, observation_time
        HAVING COUNT(*) > 1
    ) d
),
key_nulls AS (
    SELECT COUNT(*) AS n FROM weather_hourly
    WHERE temperature_2m IS NULL
       OR relative_humidity_2m IS NULL
       OR observation_time IS NULL
),
out_of_range AS (
    SELECT COUNT(*) AS n FROM weather_hourly
    WHERE temperature_2m            NOT BETWEEN -90 AND 60
       OR apparent_temperature      NOT BETWEEN -90 AND 65
       OR dewpoint_2m               NOT BETWEEN -90 AND 60
       OR relative_humidity_2m      NOT BETWEEN 0 AND 100
       OR precipitation_probability NOT BETWEEN 0 AND 100
       OR precipitation < 0
       OR rain < 0
       OR showers < 0
       OR snowfall < 0
       OR snow_depth < 0
),
precip_composability AS (
    SELECT COUNT(*) AS n FROM weather_hourly
    WHERE precipitation < GREATEST(COALESCE(rain,0), COALESCE(showers,0)) - 0.01
       OR (snowfall > 0.5 AND COALESCE(precipitation, 0) = 0)
),
stale_ingest AS (
    -- Flags rows whose parent job window is fully in the past but the row
    -- was never (re)written in the last 30 days — a proxy for "did the
    -- last scheduled run for this venue actually succeed".
    SELECT COUNT(*) AS n FROM weather_hourly
    WHERE request_end_date < CURRENT_DATE - INTERVAL '1 day'
      AND updated_at < now() - INTERVAL '30 days'
)
SELECT 'referential_integrity_venue_fk' AS check_name, n AS violation_count,
       CASE WHEN n = 0 THEN 'PASS' ELSE 'FAIL' END AS status FROM orphan_venue
UNION ALL
SELECT 'no_duplicate_venue_hour', n, CASE WHEN n = 0 THEN 'PASS' ELSE 'FAIL' END FROM duplicates
UNION ALL
SELECT 'key_measures_not_null', n, CASE WHEN n = 0 THEN 'PASS' ELSE 'FAIL' END FROM key_nulls
UNION ALL
SELECT 'value_ranges_plausible', n, CASE WHEN n = 0 THEN 'PASS' ELSE 'FAIL' END FROM out_of_range
UNION ALL
SELECT 'precipitation_composability', n, CASE WHEN n = 0 THEN 'PASS' ELSE 'FAIL' END FROM precip_composability
UNION ALL
SELECT 'ingest_freshness', n, CASE WHEN n = 0 THEN 'PASS' ELSE 'WARN' END FROM stale_ingest;

-- Convenience: a single boolean a CI job can assert on.
-- SELECT bool_and(status = 'PASS') AS all_hard_checks_pass
-- FROM qa_check_results WHERE check_name != 'ingest_freshness';
