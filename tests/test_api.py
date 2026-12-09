import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.queue_backend import InMemoryBackend


@pytest.fixture()
def client():
    main_module.set_backend(InMemoryBackend())
    return TestClient(main_module.app)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_submit_and_get_job(client):
    r = client.post("/jobs", json={"type": "send_email", "payload": {"to": "a@example.com"}})
    assert r.status_code == 201
    job = r.json()
    assert job["status"] == "pending"
    r2 = client.get(f"/jobs/{job['id']}")
    assert r2.status_code == 200 and r2.json()["id"] == job["id"]


def test_submit_unknown_type_rejected(client):
    r = client.post("/jobs", json={"type": "nope"})
    assert r.status_code == 422


def test_list_and_filter(client):
    client.post("/jobs", json={"type": "send_email", "priority": "high"})
    client.post("/jobs", json={"type": "resize_image", "priority": "low"})
    assert len(client.get("/jobs").json()) == 2
    assert len(client.get("/jobs", params={"priority": "high"}).json()) == 1
    assert len(client.get("/jobs", params={"type": "resize_image"}).json()) == 1


def test_idempotency_via_api(client):
    body = {"type": "send_email", "idempotency_key": "abc-123"}
    r1 = client.post("/jobs", json=body)
    r2 = client.post("/jobs", json=body)
    assert r1.status_code == 201 and r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]
    assert client.get("/stats").json()["total"] == 1


def test_cancel_job(client):
    job = client.post("/jobs", json={"type": "send_email"}).json()
    r = client.post(f"/jobs/{job['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r2 = client.delete(f"/jobs/{job['id']}")
    assert r2.status_code == 409


def test_stats(client):
    client.post("/jobs", json={"type": "send_email", "priority": "high"})
    s = client.get("/stats").json()
    assert s["total"] == 1
    assert s["pending_by_priority"]["high"] == 1
    assert s["dlq_count"] == 0


def test_dashboard_loads(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Task Queue Dashboard" in r.text


def test_get_missing_job_404(client):
    assert client.get("/jobs/does-not-exist").status_code == 404
