import json
import httpx
from . import db
from .config import MODE, OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
from .retrieval import retrieve


def investigate(incident_id: str) -> dict:
    incident = db.rows("SELECT * FROM incidents WHERE id=?", (incident_id,))
    if not incident:
        raise ValueError("Incident not found")
    inc = incident[0]
    evidence_rows = db.rows("SELECT * FROM evidence WHERE incident_id=? ORDER BY relevance DESC", (incident_id,))
    evidence = []
    for item in evidence_rows:
        if item["source_type"] == "event":
            source = db.rows("SELECT * FROM events WHERE id=?", (item["source_id"],))
            if source:
                event = db.event_dict(source[0])
                evidence.append({**item, "detail": event["message"], "timestamp": event["timestamp"], "service": event["service"]})
        else:
            source = db.rows("SELECT * FROM deployments WHERE id=?", (item["source_id"],))
            if source:
                d = source[0]
                evidence.append({**item, "detail": f"{d['version']}: {d['summary']}", "timestamp": d["timestamp"], "service": d["service"]})
    query = f"{inc['service']} error spike latency deployment {inc['summary']}"
    runbooks = retrieve(query)
    report = _deterministic(inc, evidence, runbooks)
    if MODE == "openai" and OPENAI_API_KEY:
        report = _model_report(inc, evidence, runbooks) or report
    db.execute("UPDATE incidents SET report=?,status='investigating' WHERE id=?", (json.dumps(report), incident_id))
    return report


def _deterministic(incident: dict, evidence: list[dict], runbooks: list[dict]) -> dict:
    deploy = next((e for e in evidence if e["source_type"] == "deployment"), None)
    errors = [e for e in evidence if e["source_type"] == "event" and "error" in e.get("detail", "").lower()]
    cause = (f"A recent deployment ({deploy['detail']}) is temporally associated with the error spike. "
             "This is a lead to verify, not proof of causation.") if deploy else "The service has an error spike; no correlated deployment was found in the available window."
    confidence = "medium" if deploy and errors else "low"
    return {
        "headline": f"Investigate elevated errors on {incident['service']}",
        "assessment": cause,
        "confidence": confidence,
        "signals": [incident["summary"]],
        "hypotheses": [{"rank": 1, "cause": "Recent change may have introduced a regression" if deploy else "Service or dependency failure",
                        "confidence": confidence, "evidence_ids": [e["id"] for e in ([deploy] if deploy else []) + errors[:3]]}],
        "confirm": ["Compare error and latency rates immediately before and after the change.",
                    "Check the affected trace IDs and inspect the failing dependency or endpoint."],
        "disconfirm": ["Check whether the same error rate began before the deployment.",
                       "Compare healthy instances running the same version."],
        "runbooks": [{"title": r["title"], "source": r["source"], "text": r["text"], "score": round(r["score"], 3)} for r in runbooks],
        "generated_by": "deterministic-local",
    }


def _model_report(incident: dict, evidence: list[dict], runbooks: list[dict]) -> dict | None:
    system = ("You are an incident analyst. Use only supplied evidence. Distinguish correlation from causation. "
              "Return JSON with headline, assessment, confidence (low/medium/high), signals, hypotheses (rank,cause,confidence,evidence_ids), confirm, disconfirm, runbooks, generated_by.")
    payload = {"incident": incident, "evidence": evidence, "runbooks": runbooks}
    try:
        response = httpx.post(f"{OPENAI_BASE_URL}/chat/completions", timeout=25,
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
            json={"model": OPENAI_MODEL, "temperature": 0, "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload)}]})
        response.raise_for_status()
        result = json.loads(response.json()["choices"][0]["message"]["content"])
        result["generated_by"] = OPENAI_MODEL
        return result
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return None
