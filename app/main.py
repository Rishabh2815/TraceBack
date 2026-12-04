import json
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from . import db
from .config import DATABASE_URL
from .models import Deployment, EventBatch, TelemetryEvent
from .scenarios import run_scenario
from .worker import process_incident, process_ingestion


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
    return {"status": "ok", "storage": "postgres" if DATABASE_URL else "sqlite"}


@app.post("/events")
def ingest_events(payload: TelemetryEvent | EventBatch, background: BackgroundTasks):
    events = payload.events if isinstance(payload, EventBatch) else [payload]
    inserted = sum(db.insert_event(e.model_dump(mode="json")) for e in events)
    background.add_task(process_ingestion)
    return {"received": len(events), "inserted": inserted, "duplicates": len(events) - inserted, "analysis": "queued"}


@app.post("/deployments")
def ingest_deployment(payload: Deployment, background: BackgroundTasks):
    inserted = db.insert_deployment(payload.model_dump(mode="json"))
    background.add_task(process_ingestion)
    return {"inserted": inserted, "id": payload.id}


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
    incident["timeline"] = db.rows("SELECT timestamp,service,severity,kind,message,id FROM events WHERE service=? AND timestamp>=? ORDER BY timestamp LIMIT 100",
                                   (incident["service"], incident["started_at"]))
    return incident


@app.post("/incidents/{incident_id}/investigate")
def reinvestigate(incident_id: str, background: BackgroundTasks):
    if not db.rows("SELECT id FROM incidents WHERE id=?", (incident_id,)):
        raise HTTPException(404, "Incident not found")
    background.add_task(process_incident, incident_id)
    return {"incident_id": incident_id, "status": "queued"}


@app.post("/demo/scenarios/{scenario_id}/trigger")
def trigger_scenario(scenario_id: str):
    try:
        return run_scenario(scenario_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
