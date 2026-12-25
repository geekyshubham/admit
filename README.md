# Admit

Bulk CSV import for the [Hospital Directory API](https://hospital-directory.onrender.com/docs). Upload up to 20 hospitals, fix problems in the browser, watch them being created, and activate them together.

![An import in progress](docs/running.png)

**Measured against the live directory:** 20 hospitals created, verified and activated in 7.0 s. Each create takes about 5.3 s, so one at a time would take about 106 s.

## Run it

```bash
docker compose up --build
```

Or, with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run uvicorn app.main:app --reload
```

Port 8000 taken? Run `HOST_PORT=8080 docker compose up --build`, or add `--port 8080` to the uvicorn command.

Open <http://localhost:8000>. Interactive API docs are at `/docs`, and sample files are in [`samples/`](samples).

## API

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
  "hospitals": [
    { "row": 1, "hospital_id": 24, "name": "Synthetic Hospital 1", "status": "created_and_activated", "error": null }
  ]
}
```

The response has every field in the brief, plus `status`, `resumable`, `message`, `filename` and timestamps. An import that takes longer than 90 s returns `202` with a `Location` to poll, and keeps running.

Errors share one shape: `{"error": {"code", "message", "request_id", "details"}}`.

## How it works

```mermaid
flowchart LR
  UI[Browser] -->|CSV| MW[Rate limit and size limit]
  API[API client] -->|CSV| MW
  MW --> P[CSV parser]
  P --> S[Import service]
  S --> ST[(In-memory batches)]
  S --> W[Batch processor]
  W --> C[Directory client]
  C -->|parallel, retried| D[Hospital Directory API]
  ST -->|WebSocket or polling| UI
```

| Module | Responsibility |
|---|---|
| `listing.py` | Filters, sorts and paginates the directory |
| `csv_parser.py` | Turns bytes into rows, errors and warnings. No I/O |
| `service.py` | Submit, resume, discard, capacity and idempotency |
| `processor.py` | Create, verify and activate one batch |
| `directory.py` | HTTP client: pooling, concurrency, retries, wake-up |
| `batches.py` | Batch state, change notifications and storage |
| `rate_limit.py`, `middleware.py` | Token buckets, body limit, security headers, request IDs |

### Decisions worth knowing

**Creates are never blindly retried.** The directory's `POST /hospitals/` isn't idempotent, so retrying after a timeout could create a duplicate. The client separates "not accepted" (connection refused, 429, 503), which is safe to retry, from "unknown" (timeout, other 5xx). For unknown rows, the processor reads the batch back, matches records to rows, and creates only what is missing.

**Every batch is verified before activation.** The processor compares the directory's records with the file, recreates any that were lost, and removes surplus copies. Activation happens only when they match.

**Invalid files create nothing.** A batch activates only as a whole, so one bad row would leave the rest inactive. All problems are reported at once, with row, line and column.

**The directory is woken first.** It sleeps when idle, and waking took 22 s when measured. One health check absorbs that wait, so 20 creates don't time out together.

**The work outlives the request.** Imports run as background tasks. Closing the tab or losing the connection doesn't stop them.

**Pagination happens here, not upstream.** The directory only offers "list everything", so this service filters, sorts and slices that list, and shares one copy between requests for 5 s. Browsers get one page at a time, but each refresh still downloads the full list from the directory.

**Safe to resubmit.** Send an `Idempotency-Key` header and a repeated upload returns the original batch.

## Limits

| Limit | Default | When exceeded |
|---|---|---|
| Hospitals per file | 20 | `422` |
| Upload size | 256 KB | `413`, without reading the rest |
| Imports, resumes and discards | 10 per minute per client | `429` with `Retry-After` |
| Validations | 60 per minute per client | `429` with `Retry-After` |
| Reads and WebSocket connections | 240 per minute per client | `429`, or close code `1008` |
| Imports running at once | 10 | `503` with `Retry-After` |
| Parallel calls to the directory | 20 across all batches | Queued |

Rate-limited routes return `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`. Every limit is an environment variable; see [`app/config.py`](app/config.py).

`CLIENT_IP_HEADER` names the proxy header that holds the client's address. Leave it unset unless a trusted proxy always overwrites that header, otherwise clients can dodge the limits. On Render it is `cf-connecting-ip`.

## Tests

```bash
uv run pytest --cov=app
uv run playwright install chromium
uv run pytest -m e2e
```

The tests run against [a fake directory](tests/fake_directory.py) that copies the live API's observed behaviour and can inject lost replies, outages, late duplicates and data loss. Browser tests cover import, fix, resume and discard on desktop and mobile.

## Deploy to Render

Push the repository, then choose **New > Blueprint** in Render and select it. [`render.yaml`](render.yaml) sets up the rest.

## Known limits

- **One process only.** Batches and rate-limit counters live in memory, as the brief allows. A restart forgets them, so an unfinished batch can't be resumed afterwards. To run several instances, move `BatchStore` and `TokenBucketLimiter` to Redis and the tasks to a queue.
- **No sign-in.** Anyone with a batch ID can view, resume or discard that batch while it is kept. IDs are random UUIDs and are never listed by the batch endpoints, but the directory itself is public and shows them.
