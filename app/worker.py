import os
import time

from .handlers import HANDLERS
from .queue_backend import get_backend


def backoff_seconds(attempt: int, base: float = 1.0) -> float:
    """Exponential backoff: base * 2 ** (attempt - 1)."""
    return base * (2 ** (attempt - 1))


def process_job(backend, job, backoff_base: float = 0.0, sleep_fn=time.sleep):
    """Run one job, retrying with exponential backoff up to max_attempts.
    On exhaustion the job is marked dead and added to the dead letter queue."""
    handler = HANDLERS[job.type]
    while True:
        job.status = "running"
        job.attempts += 1
        backend.save(job)
        try:
            job.result = handler(job.payload or {})
            job.status = "completed"
            job.error = None
            backend.save(job)
            return job
        except Exception as exc:
            job.error = str(exc)
            if job.attempts >= job.max_attempts:
                job.status = "dead"
                backend.save(job)
                backend.add_to_dlq(job)
                return job
            job.status = "failed"
            backend.save(job)
            delay = backoff_seconds(job.attempts, backoff_base)
            if delay > 0:
                sleep_fn(delay)
            job.status = "pending"
            backend.save(job)


def process_one(backend, backoff_base: float = 0.0):
    job = backend.dequeue()
    if job is None:
        return None
    return process_job(backend, job, backoff_base=backoff_base)


def run_forever():
    backend = get_backend()
    backoff_base = float(os.environ.get("BACKOFF_BASE_SECONDS", "1.0"))
    poll = float(os.environ.get("WORKER_POLL_INTERVAL", "0.5"))
    print(f"Worker started, backend={backend.name}, backoff_base={backoff_base}s", flush=True)
    while True:
        processed = process_one(backend, backoff_base=backoff_base)
        if processed is None:
            time.sleep(poll)


if __name__ == "__main__":
    run_forever()
