"""Load test: submit and process N jobs, report actual throughput.

Default mode runs in process against the in-memory backend, so it works
with no server and no Redis. With --url it submits to a running API
(enqueue only, processing depends on a running worker).
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models import Job
from app.queue_backend import InMemoryBackend
from app.worker import process_one


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", type=int, default=100)
    parser.add_argument("--url", default=None, help="Base URL of a running API, for enqueue only mode")
    args = parser.parse_args()

    if args.url:
        import httpx
        client = httpx.Client(trust_env=False, timeout=10)
        start = time.perf_counter()
        for i in range(args.jobs):
            r = client.post(f"{args.url}/jobs", json={"type": "send_email",
                            "payload": {"to": f"user{i}@example.com"}})
            r.raise_for_status()
        elapsed = time.perf_counter() - start
        print(f"Mode: API enqueue only, url={args.url}")
    else:
        backend = InMemoryBackend()
        start = time.perf_counter()
        for i in range(args.jobs):
            backend.enqueue(Job(type="send_email", payload={"to": f"user{i}@example.com"}))
        enqueued_at = time.perf_counter()
        processed = 0
        while process_one(backend) is not None:
            processed += 1
        elapsed = time.perf_counter() - start
        enqueue_elapsed = enqueued_at - start
        print(f"Mode: in-process (enqueue and process), processed={processed}")
        print(f"Enqueue throughput: {args.jobs / enqueue_elapsed:.1f} jobs/sec over {enqueue_elapsed:.3f}s")

    print(f"Jobs: {args.jobs}")
    print(f"Elapsed: {elapsed:.3f}s")
    print(f"Throughput: {args.jobs / elapsed:.1f} jobs/sec")


if __name__ == "__main__":
    main()
