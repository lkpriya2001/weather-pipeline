# Venue Weather Pipeline API

Fetches hourly weather (temperature, humidity, dewpoint, apparent
temperature, precipitation probability, precipitation, rain, showers,
snowfall, snow depth) from the [Open-Meteo Historical Forecast
API](https://open-meteo.com/en/docs/historical-forecast-api) for a venue
and date range, and persists it to a `weather_hourly` table for
downstream/frontend consumption.

## Architecture

```
Client (Postman/curl)
      │  POST /weather/fetch  { venue_id, start_date, end_date }
      ▼
API Gateway  ──(enforces openapi.yaml contract, auth/quota)
      │
      ▼
Cloud Run (FastAPI, Python)
   1. validate request + look up venue (lat/lon)
   2. call Open-Meteo hourly endpoint
   3. transform parallel arrays → rows
   4. upsert into Cloud SQL (venue_id, observation_time)
      │
      ▼
Cloud SQL (PostgreSQL) — venue, weather_hourly, qa_check_results view
```

| Concern            | GCP service                                             |
|---------------------|----------------------------------------------------------|
| API contract         | API Gateway, driven by `openapi.yaml`                    |
| Runtime               | Cloud Run (containerized FastAPI app)                    |
| Database              | Cloud SQL for PostgreSQL                                 |
| Secrets                | Secret Manager (DB password)                              |
| Container registry    | Artifact Registry                                          |
| CI/CD                  | Cloud Build (`cicd/cloudbuild.yaml`), optionally triggered by GitHub Actions |
| IaC                     | Terraform (`terraform/`)                                    |

Cloud Run connects to Cloud SQL via the [Cloud SQL Python
Connector](https://github.com/GoogleCloudPlatform/cloud-sql-python-connector)
(`app/db.py`) — no public IP or manually managed SSL certs required.

## Repository layout

```
app/                  FastAPI application (business logic)
  main.py             Routes + request/response orchestration
  config.py           Env-driven settings + the 10 hourly parameters
  db.py               SQLAlchemy engine (local URL or Cloud SQL connector)
  models.py           venue / weather_hourly ORM models
  schemas.py          Pydantic request/response models
  weather_client.py   Open-Meteo HTTP client (retries, error translation)
  processing.py       Payload → rows transform + upsert
openapi.yaml          OpenAPI 3.0 spec (source of truth for the contract)
sql/
  01_create_tables.sql  venue (seeded) + weather_hourly DDL
  02_qa_checks.sql       QA checks + qa_check_results view
terraform/             Cloud Run, Cloud SQL, Secret Manager, API Gateway, IAM
cicd/cloudbuild.yaml    test → build → push → terraform apply pipeline
.github/workflows/     Optional GitHub Actions entrypoint into Cloud Build
tests/                 Pytest suite (offline: SQLite + mocked Open-Meteo)
docker-compose.yml     Local Postgres + API stack
```

## Weather table design

```sql
weather_hourly (
  id                          SERIAL PK,
  venue_id                    INTEGER REFERENCES venue(id),
  observation_time            TIMESTAMPTZ,   -- one row per venue per hour
  temperature_2m               NUMERIC(6,2),
  relative_humidity_2m         NUMERIC(5,2),
  dewpoint_2m                  NUMERIC(6,2),
  apparent_temperature         NUMERIC(6,2),
  precipitation_probability    NUMERIC(5,2),
  precipitation                NUMERIC(7,2),
  rain                         NUMERIC(7,2),
  showers                      NUMERIC(7,2),
  snowfall                     NUMERIC(7,2),
  snow_depth                   NUMERIC(7,2),
  source                       TEXT DEFAULT 'open-meteo',
  request_start_date           DATE,           -- audit: which job produced this row
  request_end_date             DATE,
  created_at / updated_at      TIMESTAMPTZ,
  UNIQUE (venue_id, observation_time)
)
```

Design choices:
- **Grain is one row per venue per hour.** Matches the "hourly" data the
  brief asks for and is the natural join key for a frontend chart.
- **`UNIQUE (venue_id, observation_time)` + upsert** means re-running the
  same or an overlapping date range is safe (idempotent) — it refreshes
  values instead of erroring or duplicating rows.
- **`request_start_date` / `request_end_date`** record which fetch job
  produced/last-touched a row, which the `ingest_freshness` QA check and
  any re-run logic depend on.
- Full source is at `sql/01_create_tables.sql`.

## QA checks (`sql/02_qa_checks.sql`)

A `qa_check_results` view runs six checks and returns one row per check
with a violation count and `PASS`/`FAIL`/`WARN` status, so a frontend,
dashboard, or CI job can assert on it directly rather than re-deriving
the logic:

1. **Referential integrity** — every `weather_hourly.venue_id` maps to a real venue.
2. **No duplicates** — no repeated `(venue_id, observation_time)` pairs.
3. **Key measures not null** — `temperature_2m`, `relative_humidity_2m`, `observation_time` are populated.
4. **Value ranges are physically plausible** — e.g. temperature -90–60°C, humidity/precip-probability 0–100%, no negative precipitation/rain/showers/snowfall/snow depth.
5. **Precipitation composability** — `precipitation >= max(rain, showers)`, and non-trivial snowfall isn't paired with zero precipitation.
6. **Ingest freshness** (`WARN`, not `FAIL`) — flags rows whose fetch window is well in the past but haven't been refreshed recently, as a proxy for a stalled scheduled job.

```sql
SELECT * FROM qa_check_results;
-- or, for a single boolean CI can assert on:
SELECT bool_and(status = 'PASS') AS all_hard_checks_pass
FROM qa_check_results WHERE check_name != 'ingest_freshness';
```

## Running locally

Prerequisites: Docker + Docker Compose.

```bash
git clone <this-repo> && cd weather-pipeline
docker compose up --build
```

This starts Postgres (auto-applying `sql/01_create_tables.sql`, which
also seeds the three sample venues) and the API at `http://localhost:8080`.

Without Docker, you can instead run against any Postgres instance:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
psql "$DATABASE_URL" -f sql/01_create_tables.sql
export DATABASE_URL=postgresql+psycopg2://weather_app:localdevpassword@localhost:5432/weather
uvicorn app.main:app --reload --port 8080
```

## Testing the API

### curl

```bash
curl -s -X POST http://localhost:8080/weather/fetch \
  -H "Content-Type: application/json" \
  -d '{"venue_id": 1, "start_date": "2025-06-01", "end_date": "2025-06-07"}' | jq
```

Success response:
```json
{
  "status": "success",
  "venue_id": 1,
  "venue_name": "Venue1",
  "start_date": "2025-06-01",
  "end_date": "2025-06-07",
  "hours_fetched": 168,
  "rows_inserted": 168,
  "rows_updated": 0
}
```

Error example (unknown venue):
```bash
curl -s -X POST http://localhost:8080/weather/fetch \
  -H "Content-Type: application/json" \
  -d '{"venue_id": 999, "start_date": "2025-06-01", "end_date": "2025-06-01"}'
# -> 404 {"status":"error","error_code":"VENUE_NOT_FOUND","message":"No venue with id=999."}
```

### Postman

1. Import `openapi.yaml` directly (File → Import) to get a ready-made
   collection with the `/weather/fetch` request and its schema.
2. Set the collection base URL variable to `http://localhost:8080`
   (local) or the Cloud Run / API Gateway URL from `terraform output`.
3. Send the sample body above.

### Automated tests

```bash
pytest tests/ -v
```
Runs offline against an in-memory SQLite DB with the Open-Meteo call
mocked (`respx`) — no live network or cloud resources required, so it's
safe to run in CI on every push.

## Deploying to GCP

```bash
# One-time: authenticate and set the project
gcloud auth login
gcloud config set project <PROJECT_ID>

# Build & push the image
gcloud artifacts repositories create weather-repo --repository-format=docker --location=us-central1
docker build -t us-central1-docker.pkg.dev/<PROJECT_ID>/weather-repo/weather-api:latest .
docker push us-central1-docker.pkg.dev/<PROJECT_ID>/weather-repo/weather-api:latest

# Provision infra + deploy
cd terraform
terraform init
terraform apply \
  -var="project_id=<PROJECT_ID>" \
  -var="container_image=us-central1-docker.pkg.dev/<PROJECT_ID>/weather-repo/weather-api:latest" \
  -var="db_password=<CHOOSE_A_PASSWORD>"

# Apply the schema to the new Cloud SQL instance (via the Cloud SQL Auth Proxy
# or Cloud Shell), then hit the printed cloud_run_url / api_gateway_url.
psql "$DATABASE_URL" -f ../sql/01_create_tables.sql
psql "$DATABASE_URL" -f ../sql/02_qa_checks.sql
```

## CI/CD

`cicd/cloudbuild.yaml` runs on every push to `main`:

1. Install deps + run `pytest`.
2. Build the container image, tag with the commit SHA and `latest`.
3. Push to Artifact Registry.
4. Run the QA SQL checks against the target database.
5. `terraform apply` — updates Cloud Run to the new image and reconciles
   any other infra drift.

Set it up with:
```bash
gcloud builds triggers create github \
  --repo-name=<your-repo> --repo-owner=<you> --branch-pattern="^main$" \
  --build-config=cicd/cloudbuild.yaml
```

`.github/workflows/deploy.yml` is provided as an alternative if your repo
lives on GitHub and you'd rather have Actions run tests and then delegate
the build/deploy to the same `cloudbuild.yaml` (keeps one pipeline
definition instead of duplicating build logic in two places).

## Error handling summary

| Situation                                   | HTTP | error_code            |
|----------------------------------------------|------|------------------------|
| Malformed request body (missing/invalid fields, end before start) | 422 | (FastAPI validation)  |
| Date range too far in the future / beyond API limits | 400 | `DATE_OUT_OF_RANGE` / `DATE_RANGE_TOO_LARGE` |
| `venue_id` doesn't exist                     | 404  | `VENUE_NOT_FOUND`     |
| Open-Meteo unreachable / non-2xx / bad input | 502  | `WEATHER_API_ERROR`   |
| Open-Meteo response missing expected fields  | 502  | `WEATHER_API_MALFORMED` / `NO_DATA_RETURNED` |
| Database write fails                          | 500  | `DB_WRITE_FAILED`     |

Every non-2xx response returns `{"status": "error", "error_code": "...", "message": "..."}`
so a caller can branch on `error_code` programmatically rather than
parsing free text.

## Notes / assumptions

- The `venue` table is treated as pre-existing per the brief;
  `sql/01_create_tables.sql` creates it with `IF NOT EXISTS` and seeds
  the three sample rows purely so the stack is runnable standalone.
- Open-Meteo's Historical Forecast API covers recent history through a
  short forecast horizon (~16 days ahead); `MAX_DATE_RANGE_DAYS` (default
  92) and the future-date check in `app/main.py` are deliberately
  configurable rather than hardcoded, since Open-Meteo's exact coverage
  window can change.
- `precipitation` from Open-Meteo is already the combined rain + showers
  + snowfall(water-equivalent) figure — it's stored as returned, not
  recomputed, and QA check #5 only sanity-checks composability rather
  than overwriting it.
