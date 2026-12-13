import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from . import db
from .config import DATABASE_URL
from .models import Deployment, EventBatch, TelemetryEvent
from .scenarios import run_scenario


STATIC_DIR = Path(__file__).resolve().parent / "static"
@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Traceback Incident Investigator", version="1.0.0", lifespan=lifespan,
              description="Telemetry ingestion, incident detection, runbook retrieval, evidence-linked investigation.")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    return {"status": "ok", "storage": "postgres" if DATABASE_URL else "sqlite", "jobs": db.queue_stats()}


@app.get("/ops/overview")
def ops_overview():
    """Compact live data for the operations dashboard."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(hours=1)).isoformat()
    event_count = db.rows("SELECT COUNT(*) AS total FROM events WHERE timestamp>=?", (cutoff,))[0]["total"]
    latest = db.rows("SELECT timestamp FROM events ORDER BY timestamp DESC LIMIT 1")
    bucket_end = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)
    bucket_start = bucket_end - timedelta(minutes=60)
    activity_select = []
    activity_params = []
    for index in range(12):
        start = bucket_start + timedelta(minutes=index * 5)
        end = start + timedelta(minutes=5)
        activity_select.extend((
            f"SUM(CASE WHEN timestamp>=? AND timestamp<? THEN 1 ELSE 0 END) AS total_{index}",
            f"SUM(CASE WHEN timestamp>=? AND timestamp<? AND severity IN ('error','critical') THEN 1 ELSE 0 END) AS errors_{index}",
        ))
        activity_params.extend((start.isoformat(), end.isoformat(), start.isoformat(), end.isoformat()))
    activity_row = db.rows(
        f"SELECT {', '.join(activity_select)} FROM events WHERE timestamp>=? AND timestamp<?",
        (*activity_params, bucket_start.isoformat(), bucket_end.isoformat()),
    )[0]
    activity = [{
        "start": (bucket_start + timedelta(minutes=index * 5)).isoformat(),
        "total": activity_row[f"total_{index}"] or 0,
        "errors": activity_row[f"errors_{index}"] or 0,
    } for index in range(12)]
    open_count = db.rows("SELECT COUNT(*) AS total FROM incidents WHERE status NOT IN ('resolved','closed')")[0]["total"]
    configured = [
        ("gateway", os.getenv("DEMO_GATEWAY_URL", "")),
        ("inventory", os.getenv("DEMO_INVENTORY_URL", "")),
        ("payment", os.getenv("DEMO_PAYMENT_URL", "")),
    ]

    def probe(service):
        name, base_url = service
        if not base_url:
            return {"name": name, "status": "unconfigured", "latency_ms": None}
        started = perf_counter()
        try:
            with urlopen(f"{base_url.rstrip('/')}/health", timeout=0.8) as response:
                status = "healthy" if response.status == 200 else "degraded"
            return {"name": name, "status": status, "latency_ms": round((perf_counter() - started) * 1000)}
        except Exception:
            return {"name": name, "status": "unavailable", "latency_ms": None}

    with ThreadPoolExecutor(max_workers=3) as pool:
        service_status = list(pool.map(probe, configured))
    return {
        "generated_at": now.isoformat(),
        "storage": "postgres" if DATABASE_URL else "sqlite",
        "events_last_hour": event_count,
        "activity": activity,
        "latest_event_at": latest[0]["timestamp"] if latest else None,
        "open_incidents": open_count,
        "services": service_status,
        "jobs": db.queue_stats(),
    }


@app.post("/events", status_code=status.HTTP_202_ACCEPTED)
def ingest_events(payload: TelemetryEvent | EventBatch):
    events = payload.events if isinstance(payload, EventBatch) else [payload]
    inserted, job_id = db.insert_events_and_enqueue(
        [event.model_dump(mode="json") for event in events]
    )
    return {
        "received": len(events),
        "inserted": inserted,
        "duplicates": len(events) - inserted,
        "analysis": "queued" if job_id else "not_needed",
        "analysis_job_id": job_id,
    }


@app.post("/deployments", status_code=status.HTTP_202_ACCEPTED)
def ingest_deployment(payload: Deployment):
    inserted, job_id = db.insert_deployment_and_enqueue(payload.model_dump(mode="json"))
    return {"inserted": inserted, "id": payload.id, "analysis_job_id": job_id}


@app.get("/incidents")
def list_incidents():
    incidents = db.rows("SELECT * FROM incidents ORDER BY detected_at DESC LIMIT 100")
    for incident in incidents:
        incident["report"] = json.loads(incident["report"]) if incident["report"] else None
    return incidents


@app.get("/incidents/{incident_id}")
def get_incident(incident_id: str):
    inc = db.rows("SELECT * FROM incidents WHERE id=?", (incident_id,))
    if not inc:
        raise HTTPException(404, "Incident not found")
    incident = inc[0]
    incident["report"] = json.loads(incident["report"]) if incident["report"] else None
    incident["evidence"] = db.rows("SELECT * FROM evidence WHERE incident_id=? ORDER BY relevance DESC", (incident_id,))
    incident["timeline"] = db.rows("SELECT timestamp,service,severity,kind,message,id,trace_id,attributes FROM events WHERE service=? AND timestamp>=? ORDER BY timestamp LIMIT 100",
                                   (incident["service"], incident["started_at"]))
    return incident


@app.post("/incidents/{incident_id}/status")
def update_incident_status(incident_id: str, payload: dict[str, str]):
    new_status = payload.get("status", "").strip().lower()
    if new_status not in {"open", "resolved"}:
        raise HTTPException(422, "Status must be 'open' or 'resolved'")
    if not db.rows("SELECT id FROM incidents WHERE id=?", (incident_id,)):
        raise HTTPException(404, "Incident not found")
    db.execute("UPDATE incidents SET status=? WHERE id=?", (new_status, incident_id))
    return {"incident_id": incident_id, "status": new_status}

@app.post("/incidents/{incident_id}/investigate", status_code=status.HTTP_202_ACCEPTED)
def reinvestigate(incident_id: str):
    if not db.rows("SELECT id FROM incidents WHERE id=?", (incident_id,)):
        raise HTTPException(404, "Incident not found")
    job_id = db.enqueue_job("investigate_incident", {"incident_id": incident_id})
    return {"incident_id": incident_id, "status": "queued", "job_id": job_id}


@app.get("/ops/jobs/{job_id}")
def get_job_status(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@app.post("/demo/scenarios/{scenario_id}/trigger", status_code=status.HTTP_202_ACCEPTED)
def trigger_scenario(scenario_id: str):
    try:
        return run_scenario(scenario_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
