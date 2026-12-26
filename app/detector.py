from collections import Counter
from datetime import datetime, timedelta, timezone
from . import db


def detect_recent(window_minutes: int = 15) -> list[str]:
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=window_minutes)
    events = [db.event_dict(r) for r in db.rows(
        "SELECT * FROM events WHERE timestamp >= ? ORDER BY timestamp", (start.isoformat(),))]
    if len(events) < 4:
        return []
    counts = Counter(e["service"] for e in events)
    deployments = db.rows("SELECT * FROM deployments WHERE timestamp >= ? ORDER BY timestamp DESC",
                          ((now - timedelta(hours=2)).isoformat(),))
    created = []
    for service, total in counts.items():
        svc_events = [e for e in events if e["service"] == service]
        errors = [e for e in svc_events if e["severity"] in ("error", "critical")]
        error_rate = len(errors) / max(total, 1)
        latencies = [float(e["attributes"].get("latency_ms", 0)) for e in svc_events if e["attributes"].get("latency_ms")]
        avg_latency = sum(latencies) / len(latencies) if latencies else 0
        if len(errors) < 3 and not (error_rate >= 0.3 and total >= 5) and avg_latency < 1000:
            continue
        # A deterministic, explainable incident ID avoids duplicate incidents for an active service/window.
        incident_id = f"inc-{service}-{start.strftime('%Y%m%d%H%M')}"
        existing = db.rows("SELECT id FROM incidents WHERE id=?", (incident_id,))
        if existing:
            continue
        related = [d for d in deployments if d["service"] == service]
        deployed = related[0] if related else None
        severity = "critical" if error_rate >= 0.7 or len(errors) >= 8 else "high"
        summary = f"{len(errors)} error events among {total} events ({error_rate:.0%}); mean observed latency {avg_latency:.0f} ms."
        if deployed:
            summary += f" Version {deployed['version']} was deployed recently."
        db.execute("INSERT INTO incidents(id,title,status,severity,service,started_at,detected_at,summary) VALUES(?,?,?,?,?,?,?,?)",
                   (incident_id, f"Elevated errors on {service}", "investigating", severity, service,
                    min(e["timestamp"] for e in errors) if errors else start.isoformat(), now.isoformat(), summary))
        evidence = sorted(svc_events, key=lambda e: (e["severity"] not in ("error", "critical"), e["timestamp"]))[:8]
        for i, event in enumerate(evidence):
            db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (f"{incident_id}-ev-{i}", incident_id, "event", event["id"],
                 0.95 if event["severity"] in ("error", "critical") else 0.55,
                 "Error telemetry from the affected service." if event["severity"] in ("error", "critical") else "Nearby event in the incident window."))
        if deployed:
            db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (f"{incident_id}-deploy", incident_id, "deployment", deployed["id"], 0.9,
                 "Recent deployment to the affected service; temporal association is not proof of causation."))
        created.append(incident_id)
    return created
