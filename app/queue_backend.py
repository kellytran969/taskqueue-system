import heapq
import itertools
import json
import os
import threading
from typing import Optional

from .models import Job, PRIORITIES


class InMemoryBackend:
    name = "memory"

    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._heap: list = []
        self._counter = itertools.count()
        self._idem: dict[str, str] = {}
        self._dlq: list[str] = []
        self._lock = threading.Lock()

    def enqueue(self, job: Job) -> tuple[Job, bool]:
        with self._lock:
            if job.idempotency_key and job.idempotency_key in self._idem:
                return self._jobs[self._idem[job.idempotency_key]], False
            self._jobs[job.id] = job
            if job.idempotency_key:
                self._idem[job.idempotency_key] = job.id
            heapq.heappush(self._heap, (-PRIORITIES[job.priority], next(self._counter), job.id))
            return job, True

    def dequeue(self) -> Optional[Job]:
        with self._lock:
            while self._heap:
                _, _, job_id = heapq.heappop(self._heap)
                job = self._jobs.get(job_id)
                if job is not None and job.status == "pending":
                    return job
            return None

    def requeue(self, job: Job):
        with self._lock:
            job.status = "pending"
            job.touch()
            heapq.heappush(self._heap, (-PRIORITIES[job.priority], next(self._counter), job.id))

    def get(self, job_id: str) -> Optional[Job]:
        return self._jobs.get(job_id)

    def save(self, job: Job):
        with self._lock:
            job.touch()
            self._jobs[job.id] = job

    def list_jobs(self, status=None, priority=None, job_type=None, limit=100):
        jobs = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
        if status:
            jobs = [j for j in jobs if j.status == status]
        if priority:
            jobs = [j for j in jobs if j.priority == priority]
        if job_type:
            jobs = [j for j in jobs if j.type == job_type]
        return jobs[:limit]

    def add_to_dlq(self, job: Job):
        with self._lock:
            if job.id not in self._dlq:
                self._dlq.append(job.id)

    def dlq_jobs(self):
        return [self._jobs[j] for j in self._dlq if j in self._jobs]

    def stats(self):
        by_status = {}
        by_priority_pending = {"high": 0, "normal": 0, "low": 0}
        for j in self._jobs.values():
            by_status[j.status] = by_status.get(j.status, 0) + 1
            if j.status == "pending":
                by_priority_pending[j.priority] += 1
        return {
            "total": len(self._jobs),
            "by_status": by_status,
            "pending_by_priority": by_priority_pending,
            "dlq_count": len(self._dlq),
            "backend": self.name,
        }


class RedisBackend:
    """Redis backend. Jobs are stored as JSON, queues are lists per priority,
    and idempotency keys map to job ids. High priority is popped first."""

    name = "redis"

    def __init__(self, url: str):
        import redis as redis_lib

        self._r = redis_lib.Redis.from_url(url, decode_responses=True)
        self._r.ping()

    def _save(self, job: Job):
        self._r.set(f"job:{job.id}", json.dumps(job.to_dict()))

    def enqueue(self, job: Job) -> tuple[Job, bool]:
        if job.idempotency_key:
            existing = self._r.get(f"idem:{job.idempotency_key}")
            if existing:
                return self.get(existing), False
        self._save(job)
        if job.idempotency_key:
            self._r.set(f"idem:{job.idempotency_key}", job.id)
        self._r.rpush(f"queue:{job.priority}", job.id)
        return job, True

    def dequeue(self) -> Optional[Job]:
        for priority in ("high", "normal", "low"):
            job_id = self._r.lpop(f"queue:{priority}")
            if job_id:
                job = self.get(job_id)
                if job is not None and job.status == "pending":
                    return job
        return None

    def requeue(self, job: Job):
        job.status = "pending"
        job.touch()
        self._save(job)
        self._r.rpush(f"queue:{job.priority}", job.id)

    def get(self, job_id: str) -> Optional[Job]:
        raw = self._r.get(f"job:{job_id}")
        return Job.from_dict(json.loads(raw)) if raw else None

    def save(self, job: Job):
        job.touch()
        self._save(job)

    def list_jobs(self, status=None, priority=None, job_type=None, limit=100):
        jobs = []
        for key in self._r.scan_iter("job:*", count=500):
            raw = self._r.get(key)
            if raw:
                jobs.append(Job.from_dict(json.loads(raw)))
        jobs.sort(key=lambda j: j.created_at, reverse=True)
        if status:
            jobs = [j for j in jobs if j.status == status]
        if priority:
            jobs = [j for j in jobs if j.priority == priority]
        if job_type:
            jobs = [j for j in jobs if j.type == job_type]
        return jobs[:limit]

    def add_to_dlq(self, job: Job):
        self._r.rpush("dlq", job.id)

    def dlq_jobs(self):
        return [self.get(j) for j in self._r.lrange("dlq", 0, -1)]

    def stats(self):
        jobs = self.list_jobs(limit=100000)
        by_status = {}
        by_priority_pending = {"high": 0, "normal": 0, "low": 0}
        for j in jobs:
            by_status[j.status] = by_status.get(j.status, 0) + 1
            if j.status == "pending":
                by_priority_pending[j.priority] += 1
        return {
            "total": len(jobs),
            "by_status": by_status,
            "pending_by_priority": by_priority_pending,
            "dlq_count": self._r.llen("dlq"),
            "backend": self.name,
        }


def get_backend():
    url = os.environ.get("REDIS_URL")
    if url:
        try:
            return RedisBackend(url)
        except Exception:
            pass
    return InMemoryBackend()
