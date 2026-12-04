"""Reproducible local traffic benchmark for the Traceback Compose demo.

This measures synthetic checkout requests; it is not a production capacity claim.
"""
from __future__ import annotations

import argparse
import json
import math
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def get_json(url: str, timeout: float = 30) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil((pct / 100) * len(ordered)) - 1)]


def run_checkout(gateway_url: str, fault: str | None = None) -> dict[str, Any]:
    url = f"{gateway_url.rstrip('/')}/checkout"
    if fault:
        url += f"?fault={fault}"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            status = response.status
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            payload = json.loads(exc.read())
        except Exception:
            payload = {}
    except Exception as exc:  # A benchmark failure is recorded, not hidden.
        return {"fault": fault, "status": None, "latency_ms": (time.perf_counter() - started) * 1000,
                "trace_correlated": False, "error": f"{type(exc).__name__}: {exc}"}
    latency_ms = (time.perf_counter() - started) * 1000
    trace_id = payload.get("trace_id")
    child_traces = [payload.get("inventory", {}).get("trace_id"), payload.get("payment", {}).get("trace_id")]
    correlated = bool(trace_id) and all(child == trace_id for child in child_traces) if status == 200 else bool(trace_id)
    return {"fault": fault, "status": status, "latency_ms": latency_ms,
            "trace_correlated": correlated, "error": payload.get("error")}


def run_batch(gateway_url: str, count: int, concurrency: int, fault: str | None = None) -> list[dict[str, Any]]:
    results = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(run_checkout, gateway_url, fault) for _ in range(count)]
        for future in as_completed(futures):
            results.append(future.result())
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8002", help="Traceback API/dashboard base URL")
    parser.add_argument("--gateway", default="http://localhost:8001", help="Checkout gateway base URL")
    parser.add_argument("--requests", type=int, default=120, help="Healthy checkout requests")
    parser.add_argument("--concurrency", type=int, default=10, help="Concurrent request workers")
    parser.add_argument("--latency-faults", type=int, default=4, help="Slow-payment fault requests")
    parser.add_argument("--error-faults", type=int, default=4, help="Payment-error fault requests")
    args = parser.parse_args()
    if min(args.requests, args.concurrency) < 1 or min(args.latency_faults, args.error_faults) < 0:
        parser.error("requests/concurrency must be positive; fault counts cannot be negative")

    started_at = datetime.now(timezone.utc)
    api_url, gateway_url = args.api.rstrip("/"), args.gateway.rstrip("/")
    checks: dict[str, bool] = {}
    try:
        api_health = get_json(f"{api_url}/health")
        gateway_health = get_json(f"{gateway_url}/health")
        before = get_json(f"{api_url}/ops/overview")
    except Exception as exc:
        print(json.dumps({"pass": False, "error": f"Preflight failed: {exc}"}, indent=2))
        return 2

    checks["traceback_api_healthy"] = api_health.get("status") == "ok"
    checks["gateway_healthy"] = gateway_health.get("status") == "ok"
    services = {service["name"]: service["status"] for service in before.get("services", [])}
    checks["dependencies_healthy_before_run"] = all(services.get(name) == "healthy" for name in ("inventory", "payment"))

    wall_start = time.perf_counter()
    healthy_results = run_batch(gateway_url, args.requests, args.concurrency)
    healthy_wall_seconds = time.perf_counter() - wall_start
    latency_fault_results = run_batch(gateway_url, args.latency_faults, max(1, min(args.concurrency, args.latency_faults)), "payment_latency") if args.latency_faults else []
    error_fault_results = run_batch(gateway_url, args.error_faults, max(1, min(args.concurrency, args.error_faults)), "payment_error") if args.error_faults else []

    healthy_ok = [item for item in healthy_results if item["status"] == 200 and item["error"] is None]
    trace_ok = sum(bool(item["trace_correlated"]) for item in healthy_results)
    checks["healthy_requests_returned_200"] = len(healthy_ok) == args.requests
    checks["trace_ids_correlated_across_services"] = trace_ok == args.requests
    checks["latency_faults_completed_with_expected_delay"] = all(
        item["status"] == 200 and item["latency_ms"] >= 1000 for item in latency_fault_results
    )
    checks["payment_errors_surfaced_as_gateway_502"] = all(
        item["status"] == 502 and item["trace_correlated"] for item in error_fault_results
    )

    total_requests = args.requests + args.latency_faults + args.error_faults
    expected_events = total_requests * 3
    deadline = time.monotonic() + 60
    failed_jobs_before = int(before.get("jobs", {}).get("failed", 0))
    after = before
    event_delta = 0
    active_jobs = {}
    while time.monotonic() < deadline:
        try:
            after = get_json(f"{api_url}/ops/overview")
        except Exception:
            time.sleep(0.5)
            continue
        event_delta = int(after.get("events_last_hour", 0)) - int(before.get("events_last_hour", 0))
        active_jobs = after.get("jobs", {})
        if (event_delta >= expected_events
                and not any(active_jobs.get(state, 0) for state in ("queued", "processing", "retry"))):
            break
        time.sleep(0.5)
    checks["telemetry_ingested_for_each_service_call"] = event_delta >= expected_events
    checks["analysis_queue_drained"] = not any(
        active_jobs.get(state, 0) for state in ("queued", "processing", "retry")
    )
    checks["no_new_jobs_dead_lettered"] = int(active_jobs.get("failed", 0)) <= failed_jobs_before

    services_after = {s["name"]: s["status"] for s in after.get("services", [])}
    checks["all_demo_services_healthy_after_run"] = all(services_after.get(name) == "healthy" for name in ("gateway", "inventory", "payment"))
    incidents = get_json(f"{api_url}/incidents")
    incident_services = sorted({item.get("service") for item in incidents if item.get("service")})
    checks["incidents_available_after_traffic"] = isinstance(incidents, list)

    durations = [item["latency_ms"] for item in healthy_results]
    throughput = len(healthy_ok) / healthy_wall_seconds if healthy_wall_seconds else 0
    result = {
        "benchmark": "Traceback live synthetic checkout traffic",
        "started_at_utc": started_at.isoformat(),
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": "local Docker Compose; synthetic data; one host; PostgreSQL",
        "profile": {"healthy_requests": args.requests, "concurrency": args.concurrency,
                    "latency_fault_requests": args.latency_faults, "payment_error_requests": args.error_faults},
        "healthy_traffic": {
            "successes": len(healthy_ok), "failures": args.requests - len(healthy_ok),
            "requests_per_second": round(throughput, 2),
            "latency_ms": {"min": round(min(durations), 2) if durations else 0,
                           "p50": round(percentile(durations, 50), 2),
                           "p95": round(percentile(durations, 95), 2),
                           "p99": round(percentile(durations, 99), 2),
                           "max": round(max(durations), 2) if durations else 0},
            "correlated_trace_ids": trace_ok,
        },
        "fault_injection": {
            "slow_payment": {"requests": len(latency_fault_results),
                              "expected_delay_observed": sum(bool(x["status"] == 200 and x["latency_ms"] >= 1000) for x in latency_fault_results),
                              "latency_ms_p50": round(percentile([x["latency_ms"] for x in latency_fault_results], 50), 2)},
            "payment_errors": {"requests": len(error_fault_results),
                               "gateway_502_responses": sum(x["status"] == 502 for x in error_fault_results),
                               "trace_ids_returned": sum(bool(x["trace_correlated"]) for x in error_fault_results)},
        },
        "telemetry": {"expected_minimum_events": expected_events, "observed_event_delta": event_delta, "analysis_jobs": active_jobs,
                       "events_per_checkout_observed": round(event_delta / total_requests, 2) if total_requests else 0,
                       "services_healthy_after_run": {s["name"]: s["status"] for s in after.get("services", [])}},
        "incident_services_observed": incident_services,
        "checks": checks,
        "pass": all(checks.values()),
        "resume_safe_summary": (
            f"Load-tested a local three-service checkout demo with {len(healthy_ok)}/{args.requests} successful "
            f"healthy requests at {args.concurrency} concurrent workers ({throughput:.2f} req/s; "
            f"p95 {percentile(durations,95):.0f} ms); validated {trace_ok}/{args.requests} correlated traces, "
            f"{sum(x['status']==502 for x in error_fault_results)}/{args.error_faults} injected payment failures "
            f"surfacing as gateway 502s, and {event_delta} ingested telemetry events. Synthetic local benchmark; "
            "not a production capacity or customer-impact claim."
        ),
    }
    report_dir = ROOT / "reports"
    report_dir.mkdir(exist_ok=True)
    (report_dir / "benchmark_latest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    markdown = [
        "# Traceback live traffic benchmark",
        "",
        f"- **Run:** {result['started_at_utc']} UTC",
        f"- **Environment:** {result['environment']}",
        f"- **Profile:** {args.requests} healthy requests, concurrency {args.concurrency}, {args.latency_faults} slow-payment injections, {args.error_faults} payment-error injections.",
        f"- **Result:** {'PASS' if result['pass'] else 'FAIL'}",
        "",
        "## Observed results",
        "",
        f"- Healthy checkout success: {len(healthy_ok)}/{args.requests}",
        f"- Throughput: {throughput:.2f} requests/s (healthy batch wall time {healthy_wall_seconds:.2f}s)",
        f"- Healthy latency: p50 {percentile(durations,50):.2f} ms · p95 {percentile(durations,95):.2f} ms · p99 {percentile(durations,99):.2f} ms",
        f"- Correlated healthy traces: {trace_ok}/{args.requests}",
        f"- Injected payment failures returning gateway 502: {sum(x['status']==502 for x in error_fault_results)}/{args.error_faults}",
        f"- Slow-payment faults with ≥1s observed latency: {sum(bool(x['status']==200 and x['latency_ms']>=1000) for x in latency_fault_results)}/{args.latency_faults}",
        f"- Telemetry event delta: {event_delta} (expected at least {expected_events})",
        f"- Services after run: {', '.join(f'{k}={v}' for k,v in result['telemetry']['services_healthy_after_run'].items())}",
        "",
        "## Checks",
        "",
        *[f"- [{'x' if passed else ' '}] {name.replace('_',' ')}" for name, passed in checks.items()],
        "",
        "## Resume-safe wording",
        "",
        f"> {result['resume_safe_summary']}",
        "",
        "These are measurements from one local synthetic run against this Compose setup. Keep the scope and workload in the resume bullet; rerun on the target environment before making a production-scale claim.",
        "",
        "Reproduce with: `docker compose exec traceback python /app/scripts/benchmark_live.py --api http://localhost:8000 --gateway http://gateway:8080 --requests 120 --concurrency 10 --latency-faults 4 --error-faults 4`.",
    ]
    (report_dir / "benchmark_latest.md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
