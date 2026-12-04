"""Replay the known-answer demo scenario against a running Traceback API."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000"


def request(path: str, method: str = "GET"):
    req = urllib.request.Request(BASE + path, method=method)
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read())


def main() -> int:
    cases = json.loads((Path(__file__).resolve().parents[1] / "data/eval/cases.json").read_text(encoding="utf-8"))
    case = next(c for c in cases if c["scenario"] == "bad-deploy")
    result = request("/demo/scenarios/bad-deploy/trigger", "POST")
    incidents = [request(f"/incidents/{incident_id}") for incident_id in result["incident_ids"]]
    chosen = next((i for i in incidents if i["service"] == case["expected_service"]), None)
    if not chosen:
        print(json.dumps({"case_id": case["case_id"], "pass": False, "reason": "expected incident not detected", "scenario": result}, indent=2))
        return 1
    report = chosen.get("report") or {}
    runbook_text = " ".join(r.get("title", "") for r in report.get("runbooks", []))
    diagnosis = " ".join(h.get("cause", "") for h in report.get("hypotheses", []))
    supported_ids = {e["id"] for e in chosen.get("evidence", [])}
    referenced_ids = {eid for hypothesis in report.get("hypotheses", []) for eid in hypothesis.get("evidence_ids", [])}
    checks = {
        "service_match": chosen["service"] == case["expected_service"],
        "diagnosis_mentions_change": any(word in diagnosis.lower() for word in ("deployment", "change", "regression")),
        "runbook_retrieved": case["expected_runbook"].lower() in runbook_text.lower(),
        "evidence_ids_resolve": bool(referenced_ids) and referenced_ids.issubset(supported_ids),
        "causality_qualified": "not proof" in report.get("assessment", "").lower() or "hypothesis" in report.get("assessment", "").lower(),
    }
    output = {"case_id": case["case_id"], "pass": all(checks.values()), "checks": checks,
              "incident_id": chosen["id"], "scenario_run_id": result["scenario_run_id"]}
    print(json.dumps(output, indent=2))
    return 0 if output["pass"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"Could not reach Traceback API at {BASE}: {exc}", file=sys.stderr)
        raise SystemExit(2)
