# Distributed Task Queue System

A background job queue with a FastAPI API, priority queues, a separate worker process, retries with exponential backoff, a dead letter queue, and idempotent job submission. It runs on Redis in Docker, or on an in-memory backend with no external services for local development and tests.

Job handlers are simulated on purpose. `send_email`, `generate_report`, and `resize_image` return realistic result objects without doing real external work, and `fail_always` always raises so the retry and dead letter flow can be demonstrated.

## Architecture

```mermaid
flowchart LR
    Client -->|POST /jobs| API[FastAPI API]
    API --> Backend{Queue backend}
    Backend -->|REDIS_URL set| Redis[(Redis lists per priority)]
    Backend -->|no REDIS_URL| Memory[(In-memory heap)]
    Worker[Worker: python -m app.worker] -->|dequeue high, normal, low| Backend
    Worker --> Handlers[Simulated handlers]
    Worker -->|attempts exhausted| DLQ[Dead letter queue]
    API -->|GET /stats, GET /jobs| Backend
    Dashboard[Dashboard at /] --> API
```

Components:

* `app/main.py`: API, validation, stats, and the dashboard page.
* `app/queue_backend.py`: two backends behind one interface. Redis stores jobs as JSON, one list per priority, and idempotency keys as separate keys. The in-memory backend uses a heap ordered by priority, then submission order.
* `app/worker.py`: worker loop plus `process_job`, which owns the retry policy.
* `app/handlers.py`: simulated job handlers.
* `app/models.py`: the `Job` record and the allowed types, priorities, and statuses.

## Run locally (no Redis needed)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
```

In a second terminal, start a worker. Note: with the in-memory backend the API and the worker each hold their own queue, so the worker is mainly useful with Redis. Local API demos and the test suite use the in-memory backend in one process.

```bash
.venv/bin/python -m app.worker
```

Open http://localhost:8000/ for the dashboard and http://localhost:8000/docs for the API docs.

## Run with Docker

```bash
docker compose up --build
```

This starts three services: `redis`, `api` on port 8000, and `worker`, both connected to Redis through `REDIS_URL=redis://redis:6379/0`.

## API examples

Submit a job:

```bash
curl -X POST http://localhost:8000/jobs -H 'Content-Type: application/json' -d '{"type": "send_email", "payload": {"to": "a@example.com"}, "priority": "high", "idempotency_key": "welcome-email-42"}'
```

Check it, list jobs, cancel, and view stats:

```bash
curl http://localhost:8000/jobs/<job_id>
curl 'http://localhost:8000/jobs?status=pending&priority=high'
curl -X POST http://localhost:8000/jobs/<job_id>/cancel
curl http://localhost:8000/stats
curl http://localhost:8000/health
curl http://localhost:8000/dlq
```

Endpoints: `POST /jobs`, `GET /jobs/{id}`, `GET /jobs` (filter by `status`, `priority`, `type`), `DELETE /jobs/{id}`, `POST /jobs/{id}/cancel`, `GET /stats`, `GET /dlq`, `GET /health`, and `GET /` for the dashboard.

## Design decisions

* Priority: three levels (high, normal, low). The worker always drains high before normal and normal before low. Within one priority, jobs run in submission order. This is simple and predictable, and it can starve low priority jobs under constant high load, which is noted under limitations.
* Retries and backoff: a failed job is retried up to `max_attempts` times (default 3). The delay between attempts is `base * 2 ** (attempt - 1)`, so with a 1 second base the waits are 1s, 2s, and 4s. Backoff spreads out retries so a struggling downstream service is not hit in a tight loop.
* Dead letter queue: when attempts are exhausted the job is marked `dead` and added to the DLQ instead of being dropped. The failure error is kept on the job, so the DLQ is an inspection list for manual follow up, not a silent failure.
* Idempotency: if a submit repeats an `idempotency_key`, the API returns the original job with status 200 instead of creating a duplicate. The first submit returns 201. This makes client retries safe.
* Backend choice: Redis and in-memory backends share one interface. Redis is the shared, multi-process option. The in-memory fallback keeps the project runnable and testable anywhere, at the cost of durability and sharing.

## Tests and load test

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/load_test.py --jobs 5000
.venv/bin/python scripts/load_test.py --jobs 200 --url http://127.0.0.1:8000
```

Verified locally during development: 15 tests passed. An API load run submitted 200 jobs over local HTTP at 766.0 jobs/sec. An in-process run processed 5,000 simulated jobs end to end. See `RESUME_BULLETS.md` for the exact measured numbers and their context.

## Limitations

* Simulated handlers: no real email is sent and no real image is resized.
* The in-memory backend loses all jobs on restart and is not shared between processes, so API and worker need Redis to cooperate.
* Strict priority can starve low priority jobs. A production version would add aging, so waiting jobs gain priority over time.
* No authentication, no per-user quotas, and no delayed or scheduled jobs.
* Redis job listing scans keys, which is fine at this scale and would need an index at larger scale.
