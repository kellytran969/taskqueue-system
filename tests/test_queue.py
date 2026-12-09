import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models import Job
from app.queue_backend import InMemoryBackend
from app.worker import process_job, process_one, backoff_seconds


def test_enqueue_and_get():
    b = InMemoryBackend()
    job, created = b.enqueue(Job(type="send_email", payload={"to": "a@example.com"}))
    assert created is True
    fetched = b.get(job.id)
    assert fetched is not None and fetched.type == "send_email" and fetched.status == "pending"


def test_priority_ordering():
    b = InMemoryBackend()
    b.enqueue(Job(type="send_email", priority="low"))
    b.enqueue(Job(type="send_email", priority="normal"))
    b.enqueue(Job(type="send_email", priority="high"))
    b.enqueue(Job(type="send_email", priority="high"))
    order = [b.dequeue().priority for _ in range(4)]
    assert order == ["high", "high", "normal", "low"]


def test_idempotency_dedup():
    b = InMemoryBackend()
    j1, c1 = b.enqueue(Job(type="send_email", idempotency_key="key-1"))
    j2, c2 = b.enqueue(Job(type="send_email", idempotency_key="key-1"))
    assert c1 is True and c2 is False
    assert j1.id == j2.id
    assert b.stats()["total"] == 1


def test_retry_leads_to_dlq():
    b = InMemoryBackend()
    job, _ = b.enqueue(Job(type="fail_always", max_attempts=3))
    result = process_job(b, job, backoff_base=0.0)
    assert result.status == "dead"
    assert result.attempts == 3
    assert b.stats()["dlq_count"] == 1
    assert b.dlq_jobs()[0].id == job.id


def test_successful_job_completes():
    b = InMemoryBackend()
    job, _ = b.enqueue(Job(type="generate_report", payload={"name": "q1", "rows": 10}))
    result = process_one(b)
    assert result.status == "completed"
    assert result.attempts == 1
    assert result.result["rows"] == 10


def test_backoff_is_exponential():
    assert backoff_seconds(1, base=1.0) == 1.0
    assert backoff_seconds(2, base=1.0) == 2.0
    assert backoff_seconds(3, base=1.0) == 4.0
