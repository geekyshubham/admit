<img src="app/static/favicon.svg" alt="" width="64" height="64">

# Admit

[![CI](https://github.com/geekyshubham/admit/actions/workflows/ci.yml/badge.svg)](https://github.com/geekyshubham/admit/actions/workflows/ci.yml)

Admit imports hospitals from a CSV into the [Hospital Directory API](https://hospital-directory.onrender.com/docs). It checks the file, creates up to 20 hospitals in parallel, verifies them, then activates them together. It is a FastAPI service with a web interface and a documented API.

**Live app: <https://admit-05te.onrender.com>** ([API reference](https://admit-05te.onrender.com/#/api)). It runs on a free plan that sleeps when idle, so the first visit can take up to a minute.

![The built-in explainer: drop a CSV, fix a row, import, and watch the batch go live](docs/tour.webp)

**Measured against the live directory:** 20 hospitals created, verified and activated in 7.0 s. Each create takes about 5.3 s, so one at a time would take about 106 s.

## Contents

- [Quick start](#quick-start)
- [Using the app](#using-the-app)
- [Using the API](#using-the-api)
- [CSV rules](#csv-rules)
- [How it works](#how-it-works)
- [What the brief asked for](#what-the-brief-asked-for)
- [Limits and settings](#limits-and-settings)
- [Security](#security)
- [Project layout](#project-layout)
- [Tests](#tests)
- [Deploy to Render](#deploy-to-render)
- [Troubleshooting](#troubleshooting)
- [Known limits](#known-limits)

## Quick start

With Docker:

```bash
git clone https://github.com/geekyshubham/admit.git
cd admit
docker compose up --build
```

Or with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run uvicorn app.main:app --reload
```

Open <http://localhost:8000>. There is nothing to configure: no database, no keys, no accounts.

The app talks to the real directory, so an import creates real records there. To try it without doing that, watch the explainer or use the validate endpoint.

## Using the app

1. **Add a file.** Drop a CSV on the page, choose one, or press **Use sample data**. Ready-made files are in [`samples/`](samples).
2. **Fix any problems.** Rows with problems turn red and say what's wrong. Edit the cell and it is checked again. Nothing has been created yet.
3. **Import.** Each mark on the dial is one hospital. You can close the tab, and the import carries on.
4. **If something fails,** resume to retry only what's missing, or discard the batch to remove what was created.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/running-dark.png">
  <img alt="An import in progress, with 6 of 12 hospitals created" src="docs/running-light.png">
</picture>

A short explainer plays on the first visit. Replay it with **How it works**. **Directory** searches, filters and pages through every hospital. The theme follows your system until you change it with the button at the top right.

## Using the API

```bash
curl -F file=@samples/hospitals.csv http://localhost:8000/hospitals/bulk
```

```json
{
  "batch_id": "72d3489a-b092-469e-83e4-578146b7eba6",
  "total_hospitals": 20,
  "processed_hospitals": 20,
  "failed_hospitals": 0,
  "processing_time_seconds": 7.0,
  "batch_activated": true,
  "status": "completed",
  "resumable": false,
  "message": null,
  "filename": "hospitals.csv",
  "created_at": "2026-01-15T09:30:00Z",
  "updated_at": "2026-01-15T09:30:07Z",
  "hospitals": [
    { "row": 1, "hospital_id": 24, "name": "Northgate General Hospital", "status": "created_and_activated", "error": null }
  ]
}
```

The `hospitals` list is shortened here. It has one entry per row.

| Method | Path | What it does |
|---|---|---|
| `POST` | `/hospitals/bulk` | Import a CSV (`file` form field). Returns the full result when finished |
| `POST` | `/hospitals/bulk?wait=false` | Same, but returns `202` at once so you can follow progress |
| `POST` | `/hospitals/bulk/validate` | Check a CSV without importing it |
| `GET` | `/hospitals/bulk/{batch_id}` | Progress and results (polling) |
| `WS` | `/hospitals/bulk/{batch_id}/ws` | Progress and results (live) |
| `POST` | `/hospitals/bulk/{batch_id}/resume` | Retry only what is missing from a failed batch |
| `DELETE` | `/hospitals/bulk/{batch_id}` | Discard a failed batch and remove its hospitals |
| `GET` | `/hospitals` | List the directory, newest first. Takes `page`, `page_size` (up to 100), `q`, `active` and `batch_id` |
| `GET` | `/health`, `/health/directory` | Service health and directory status |

- **Long imports:** after 90 s the response is `202` with a `Location` to poll, and the import keeps running.
- **Safe to resubmit:** send an `Idempotency-Key` header, and repeating the upload returns the original batch.
- **Errors** share one shape: `{"error": {"code", "message", "request_id", "details"}}`. Check `code`, which doesn't change.

The full reference is in the app under **API** (or `/docs`). It lists every field, limit and error code, has cURL, Python and JavaScript samples, and can send real requests. It is built from `/openapi.json`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/api-dark.png">
  <img alt="The API reference, showing the import endpoint with a code sample and response" src="docs/api-light.png">
</picture>

## CSV rules

```csv
name,address,phone
General Hospital,"123 Main St, Springfield",555-1234
Harbour Clinic,9 Pier St,
```

| Part | Rule |
|---|---|
| File | UTF-8, comma-separated, up to 20 hospitals and 256 KB. The first line is a header, in any order and any case |
| `name` | Required, up to 200 characters |
| `address` | Required, up to 300 characters. Put it in quotes if it contains commas |
| `phone` | Optional, 3 to 20 digits, with an optional extension such as `x12` |
| Text | No control, hidden or direction-changing characters. `name` and `address` can't start with `=`, `+`, `-` or `@` |

All problems are reported at once, with row, line and column. Repeated hospitals and extra columns only cause a warning. [`samples/hospitals-with-errors.csv`](samples/hospitals-with-errors.csv) shows several problems together.

## How it works

```mermaid
flowchart LR
  UI[Browser] -->|CSV| MW[Origin, rate and size checks]
  API[API client] -->|CSV| MW
  MW --> P[CSV parser]
  P --> S[Import service]
  S --> ST[(In-memory batches)]
  S --> W[Batch processor]
  W --> ST
  W --> C[Directory client]
  C -->|parallel, retried| D[Hospital Directory API]
  ST -->|WebSocket or polling| UI
```

One import, step by step:

```mermaid
sequenceDiagram
  participant U as Client
  participant A as Admit
  participant D as Hospital Directory
  U->>A: POST /hospitals/bulk (CSV)
  A->>A: Validate every row
  A->>D: Wake it if it is asleep
  par Up to 20 at once
    A->>D: POST /hospitals/ (with batch ID)
  end
  A->>D: GET /hospitals/batch/{id}
  A->>A: Compare with the file, repair any difference
  A->>D: PATCH /hospitals/batch/{id}/activate
  A-->>U: Result for every row
```

The states a batch moves through:

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> connecting
  connecting --> creating
  creating --> verifying
  verifying --> creating: some are missing
  verifying --> activating: all present
  activating --> completed
  connecting --> failed
  verifying --> failed
  activating --> failed
  failed --> queued: resume
  failed --> discarding: discard
  discarding --> discarded
  completed --> [*]
  discarded --> [*]
```

### Decisions worth knowing

**Creates are never blindly retried.** The directory's `POST /hospitals/` isn't idempotent, so retrying after a timeout could create a duplicate. The client separates "not accepted" (connection refused, 429, 503), which is safe to retry, from "unknown" (timeout, other 5xx). For unknown rows, the processor reads the batch back, matches records to rows, and creates only what is missing.

**Every batch is verified before activation.** The processor compares the directory's records with the file, recreates any that were lost, and removes surplus copies. Activation happens only when they match.

**Invalid files create nothing.** A batch activates only as a whole, so one bad row would leave the rest inactive.

**The directory is woken first.** It sleeps when idle, and waking took 22 s when measured. One health check absorbs that wait, so 20 creates don't time out together.

**The work outlives the request.** Imports run as background tasks. Closing the tab or losing the connection doesn't stop them.

**Pagination happens here, not upstream.** The directory only offers "list everything", so this service filters, sorts and slices that list, and shares one copy between requests for 5 s. Browsers get one page at a time, but each refresh still downloads the full list from the directory.

**HTTP/1.1 to the directory.** HTTP/2 was measured too: it wasn't clearly faster for 20 creates, and 2 of them failed in one of the two runs.

## What the brief asked for

| Requirement | Where it is |
|---|---|
| `POST /hospitals/bulk` with a CSV, up to 20 hospitals | [`routes.py`](app/routes.py), [`csv_parser.py`](app/csv_parser.py) |
| Batch ID, a create call per hospital, then activation | [`service.py`](app/service.py), [`processor.py`](app/processor.py) |
| Full results | Every field in the brief, plus `status`, `resumable`, `message`, `filename` and timestamps |
| Bonus: performance | Parallel creates over pooled connections, cached lists and assets |
| Bonus: progress tracking | WebSocket and polling |
| Bonus: resume | `POST /hospitals/bulk/{batch_id}/resume` |
| Bonus: CSV validation | `POST /hospitals/bulk/validate`, and live checks in the browser |
| Bonus: testing | Unit, integration, failure, security and browser tests |
| Bonus: Docker | [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml) |

## Limits and settings

Every setting is an environment variable. The ones you are most likely to change:

| Variable | Default | What it limits | When exceeded |
|---|---|---|---|
| `MAX_ROWS` | 20 | Hospitals per file | `422` |
| `MAX_UPLOAD_BYTES` | 262144 | Upload size | `413`, without reading the rest |
| `UPLOAD_TIMEOUT_SECONDS` | 20 | Time to receive an upload | `408` |
| `RATE_LIMIT_IMPORT_PER_MINUTE` | 10 | Imports, resumes and discards per client | `429` with `Retry-After` |
| `RATE_LIMIT_VALIDATE_PER_MINUTE` | 60 | Validations per client | `429` with `Retry-After` |
| `RATE_LIMIT_READ_PER_MINUTE` | 240 | Reads and WebSocket connections per client | `429`, or close code `1008` |
| `MAX_ACTIVE_BATCHES_PER_CLIENT` | 3 | Imports one client can run at once | `429` with `Retry-After` |
| `MAX_ACTIVE_BATCHES` | 10 | Imports running at once, in total | `503` with `Retry-After` |
| `DIRECTORY_MAX_CONCURRENCY` | 20 | Parallel calls to the directory | Queued |
| `BATCH_TTL_SECONDS` | 86400 | How long a batch is kept | `404` |

| Variable | Default | What it does |
|---|---|---|
| `DIRECTORY_BASE_URL` | The directory in the brief | Which directory to import into |
| `CLIENT_IP_HEADER` | Not set | Proxy header holding the client's address |
| `LOG_LEVEL` | `INFO` | Detail in the JSON logs |

The rest are in [`app/config.py`](app/config.py). Rate-limited routes return `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`.

Leave `CLIENT_IP_HEADER` unset unless a trusted proxy always overwrites that header, otherwise clients can dodge the limits. On Render it is `cf-connecting-ip`.

## Security

| Risk | What stops it |
|---|---|
| Spreadsheet formulas in a CSV | Names and addresses can't start with `=`, `+`, `-` or `@`, full-width forms included |
| Look-alike or hidden text | Control, zero-width and direction-changing characters are rejected, and text is normalised to NFC |
| Script injection | Values are only ever rendered as text, under a `default-src 'self'` policy with no inline or third-party code |
| Imports triggered by another website | Writes with a foreign `Origin` get `403` |
| One client using every import slot | Per-client cap on running imports, on top of the rate limits |
| Slow or oversized uploads | Time and size limits, applied before parsing |
| Oversized or malformed directory replies | Replies are capped at 5 MB and checked against a model |
| Vulnerable dependencies | Locked with hashes, audited by `pip-audit` in CI, with weekly Dependabot updates |

[`tests/test_security.py`](tests/test_security.py) covers the request-level protections. The container runs as a non-root user, and Compose adds a read-only filesystem and drops all capabilities.

There is no sign-in. See [Known limits](#known-limits) before using this with real data.

## Project layout

```text
app/
  main.py            Builds the app and connects the parts
  routes.py          HTTP and WebSocket endpoints
  schemas.py         Response models
  csv_parser.py      Turns bytes into rows, errors and warnings, with no I/O
  service.py         Submit, resume, discard, capacity and idempotency
  processor.py       Creates, verifies and activates one batch
  directory.py       Directory client: pooling, concurrency, retries, wake-up
  batches.py         Batch state, change notifications and storage
  listing.py         Filters, sorts and pages the directory
  rate_limit.py      Token buckets
  middleware.py      Size, time, rate and origin checks, security headers, request IDs
  errors.py          Error types and their responses
  observability.py   JSON logs
  api_docs.py        Examples, error list and CSV rules behind the API reference
  static_files.py    Versioned asset URLs, cached for a year
  static/            The interface: Preact modules and one stylesheet, no build step
tests/
  fake_directory.py  A stand-in for the directory that can lose replies, fail and drop data
  e2e/               Browser tests
samples/             CSV files to try
```

## Tests

```bash
uv run pytest --cov=app
uv run playwright install chromium
uv run pytest -m e2e
```

- **99 unit and API tests** cover 98% of the backend. They run against [a fake directory](tests/fake_directory.py) that copies the live API's observed behaviour and can inject lost replies, outages, late duplicates and data loss.
- **13 browser journeys**, each on desktop and mobile, cover importing, fixing, resuming, discarding, paging, themes, the explainer and the API reference.

CI also runs Ruff, mypy in strict mode, `pip-audit` and a Docker build on every push.

## Deploy to Render

1. Open [this blueprint link](https://dashboard.render.com/blueprint/new?repo=https%3A%2F%2Fgithub.com%2Fgeekyshubham%2Fadmit) and sign in.
2. Press **Apply**. [`render.yaml`](render.yaml) sets up the rest, on the free plan.

## Troubleshooting

| What you see | What to do |
|---|---|
| "Directory waking up" | Wait up to a minute. The directory sleeps when it's idle, and the import continues once it's awake |
| Port 8000 is in use | Run `HOST_PORT=8080 docker compose up --build`, or add `--port 8080` to the uvicorn command |
| "Batch not found" | Batches are kept for 24 hours and lost on restart. Activated hospitals are still in the directory |
| `403 cross_site_request` | A page on another site made the request. Call the API from a server or the app itself |
| `docker compose` asks for a newer buildx | Update Docker, or run `DOCKER_BUILDKIT=0 docker build -t admit . && docker run -p 8000:8000 admit` |

## Known limits

- **One process only.** Batches and rate-limit counters live in memory, as the brief allows. A restart forgets them, so an unfinished batch can't be resumed afterwards. To run several instances, move `BatchStore` and `TokenBucketLimiter` to Redis and the tasks to a queue.
- **No sign-in.** Anyone with a batch ID can view, resume or discard that batch while it is kept. IDs are random UUIDs and are never listed by the batch endpoints, but the directory itself is public and shows them.

## Credits

Icons are from [Lucide](https://lucide.dev) (ISC), brand logos from [Simple Icons](https://simpleicons.org) (CC0), and the typeface is [Figtree](https://github.com/erikdkennedy/figtree) (OFL). Logos belong to their owners.
