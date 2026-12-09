import os
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .models import Job, JOB_TYPES, PRIORITIES
from .queue_backend import get_backend

app = FastAPI(title="Distributed Task Queue System", version="1.0.0")
backend = get_backend()


def set_backend(new_backend):
    global backend
    backend = new_backend
    return backend


class JobCreate(BaseModel):
    type: str
    payload: dict = Field(default_factory=dict)
    priority: str = "normal"
    idempotency_key: Optional[str] = None
    max_attempts: int = 3


@app.get("/health")
def health():
    return {"status": "ok", "backend": backend.name}


@app.post("/jobs", status_code=201)
def submit_job(body: JobCreate, response: Response):
    if body.type not in JOB_TYPES:
        raise HTTPException(status_code=422, detail=f"Unknown job type. Allowed: {JOB_TYPES}")
    if body.priority not in PRIORITIES:
        raise HTTPException(status_code=422, detail=f"Unknown priority. Allowed: {list(PRIORITIES)}")
    if not (1 <= body.max_attempts <= 10):
        raise HTTPException(status_code=422, detail="max_attempts must be between 1 and 10")
    job = Job(type=body.type, payload=body.payload, priority=body.priority,
              idempotency_key=body.idempotency_key, max_attempts=body.max_attempts)
    saved, created = backend.enqueue(job)
    if not created:
        response.status_code = 200
    return saved.to_dict()


@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    job = backend.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.to_dict()


@app.get("/jobs")
def list_jobs(status: Optional[str] = None, priority: Optional[str] = None,
              type: Optional[str] = None, limit: int = Query(100, ge=1, le=1000)):
    return [j.to_dict() for j in backend.list_jobs(status=status, priority=priority, job_type=type, limit=limit)]


@app.delete("/jobs/{job_id}")
def delete_job(job_id: str):
    return cancel_job(job_id)


@app.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    job = backend.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status in ("completed", "dead", "cancelled"):
        raise HTTPException(status_code=409, detail=f"Cannot cancel a job in status {job.status}")
    job.status = "cancelled"
    backend.save(job)
    return job.to_dict()


@app.get("/stats")
def stats():
    return backend.stats()


@app.get("/dlq")
def dlq():
    return [j.to_dict() for j in backend.dlq_jobs()]


DASHBOARD = """<!doctype html>
<html><head><title>Task Queue Dashboard</title>
<style>body{font-family:system-ui,sans-serif;margin:2rem}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:4px 8px}</style>
</head><body>
<h1>Task Queue Dashboard</h1>
<div id="stats">Loading...</div>
<h2>Recent jobs</h2>
<table><thead><tr><th>ID</th><th>Type</th><th>Priority</th><th>Status</th><th>Attempts</th></tr></thead>
<tbody id="rows"></tbody></table>
<script>
async function refresh(){
  const s = await (await fetch('/stats')).json();
  document.getElementById('stats').textContent = JSON.stringify(s);
  const jobs = await (await fetch('/jobs?limit=20')).json();
  document.getElementById('rows').innerHTML = jobs.map(j =>
    `<tr><td>${j.id.slice(0,8)}</td><td>${j.type}</td><td>${j.priority}</td><td>${j.status}</td><td>${j.attempts}</td></tr>`).join('');
}
refresh(); setInterval(refresh, 3000);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return DASHBOARD


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
