from datetime import datetime, timedelta, timezone
from uuid import uuid4
from . import db
from .models import TelemetryEvent


def run_scenario(scenario_id: str, *, queue_analysis: bool = True) -> dict:
    if scenario_id != "bad-deploy":
        raise ValueError("Unknown scenario. Available: bad-deploy")
    now = datetime.now(timezone.utc)
    run_id = str(uuid4())[:8]
    service = "checkout"
    deploy = {"id": f"deploy-{run_id}", "timestamp": now.isoformat(), "service": service,
              "version": "v2.4.1", "summary": "Raised connection pool size; introduced timeout regression", "environment": "demo"}
    events = []
    for i in range(10):
        ts = now - timedelta(minutes=8) + timedelta(seconds=i * 25)
        event = TelemetryEvent(id=f"{run_id}-baseline-{i}", timestamp=ts, service=service,
            kind="request", severity="info", message="POST /checkout completed", trace_id=f"trace-{run_id}-{i}",
            attributes={"status_code": 200, "latency_ms": 90 + i * 3, "scenario_run": run_id}).model_dump(mode="json")
        events.append(event)
    for i in range(12):
        ts = now - timedelta(minutes=3) + timedelta(seconds=i * 12)
        is_error = i % 4 != 0
        event = TelemetryEvent(id=f"{run_id}-fault-{i}", timestamp=ts, service=service,
            kind="request", severity="error" if is_error else "warning",
            message="ERROR upstream payment request timed out" if is_error else "WARN retrying upstream request",
            trace_id=f"trace-{run_id}-{i}", attributes={"status_code": 504 if is_error else 200,
            "latency_ms": 2100 + i * 75, "scenario_run": run_id}).model_dump(mode="json")
        events.append(event)
    inserted, deployment_inserted, job_id = db.record_scenario(deploy, events, queue_analysis=queue_analysis)
    return {"scenario_run_id": run_id, "events_written": inserted, "deployments_written": int(deployment_inserted),
            "incident_ids": [], "analysis_job_id": job_id, "message": "Bad deployment scenario injected; analysis queued."}
