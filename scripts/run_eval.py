"""Replay the known-answer demo scenario against a running Traceback API."""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000"
ROOT = Path(__file__).resolve().parents[1]


def request(path: str, method: str = "GET"):
    req = urllib.request.Request(BASE + path, method=method)
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read())


def main() -> int:
    cases = json.loads((ROOT / "data/eval/cases.json").read_text(encoding="utf-8"))
    case = next(c for c in cases if c["scenario"] == "bad-deploy")
    incidents_before = request("/incidents")
    incident_ids_before = {incident["id"] for incident in incidents_before}
    result = request("/demo/scenarios/bad-deploy/trigger", "POST")
    job_id = result.get("analysis_job_id")
    if job_id:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            job = request(f"/ops/jobs/{job_id}")
            if job["status"] == "succeeded":
                break
            if job["status"] == "failed":
                raise RuntimeError(f"Scenario analysis job failed: {job_id}")
            time.sleep(0.25)
        else:
            raise TimeoutError(f"Scenario analysis job did not finish: {job_id}")
    incident_ids = list(result.get("incident_ids", []))
    reused_existing = False
    if not incident_ids:
        # Detection is idempotent within a rolling time bucket. Reuse the current
        # open incident for report-quality checks when the scenario already ran.
        candidates = [i for i in request("/incidents") if i.get("service") == case["expected_service"]]
        if candidates:
            incident_ids = [candidates[0]["id"]]
            reused_existing = candidates[0]["id"] in incident_ids_before
    incidents = [request(f"/incidents/{incident_id}") for incident_id in incident_ids]
    chosen = next((i for i in incidents if i["service"] == case["expected_service"]), None)
    if not chosen:
        output = {"case_id": case["case_id"], "pass": False, "reason": "expected incident not detected",
                  "scenario_run_id": result["scenario_run_id"], "incident_reused": False}
        write_report(output)
        print(json.dumps(output, indent=2))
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
              "incident_id": chosen["id"], "incident_reused": reused_existing,
              "scenario_run_id": result["scenario_run_id"]}
    write_report(output)
    print(json.dumps(output, indent=2))
    return 0 if output["pass"] else 1


def write_report(output: dict) -> None:
    report_dir = ROOT / "reports"
    report_dir.mkdir(exist_ok=True)
    (report_dir / "evaluation_latest.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
        print(f"Could not reach Traceback API at {BASE}: {exc}", file=sys.stderr)
        raise SystemExit(2)

