from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import fmean, pstdev
from . import db

# Keep the minimum incident window large enough to avoid one-off noise. Baselines
# use only prior active windows with enough traffic; cold-start guards apply when
# no usable history exists and remain as absolute safety floors thereafter.
MIN_CURRENT_EVENTS = 5
MIN_CURRENT_ERRORS = 3
MIN_ERROR_RATE = 0.30
MIN_MEAN_LATENCY_MS = 1000.0
BASELINE_LOOKBACK_HOURS = 24
BASELINE_WINDOW_MINUTES = 15
BASELINE_MIN_EVENTS = 5
ERROR_RATE_SIGMA = 3.0
LATENCY_SIGMA = 3.0
ERROR_RATE_STD_FLOOR = 0.05
LATENCY_STD_FLOOR_MS = 50.0


def _event_values(events: list[dict]) -> tuple[int, int, float]:
    errors = sum(event["severity"] in ("error", "critical") for event in events)
    latencies = []
    for event in events:
        raw = event.get("attributes", {}).get("latency_ms")
        try:
            latency = float(raw)
        except (TypeError, ValueError):
            continue
        if latency >= 0:
            latencies.append(latency)
    return errors, len(latencies), fmean(latencies) if latencies else 0.0


def _baseline_for_service(events: list[dict], service: str, start: datetime) -> dict:
    """Compute traffic-weighted recent error/latency baselines for one service."""
    bucket_seconds = BASELINE_WINDOW_MINUTES * 60
    grouped: dict[int, list[dict]] = defaultdict(list)
    for event in events:
        if event["service"] != service:
            continue
        timestamp = datetime.fromisoformat(event["timestamp"])
        if timestamp >= start:
            continue
        bucket = int(timestamp.timestamp()) // bucket_seconds
        grouped[bucket].append(event)

    error_rates = []
    latency_means = []
    for bucket_events in grouped.values():
        if len(bucket_events) < BASELINE_MIN_EVENTS:
            continue
        error_count, latency_count, latency_mean = _event_values(bucket_events)
        error_rates.append(error_count / len(bucket_events))
        if latency_count:
            latency_means.append(latency_mean)

    return {
        "windows": len(error_rates),
        "error_rate_mean": fmean(error_rates) if error_rates else 0.0,
        "error_rate_std": pstdev(error_rates) if len(error_rates) > 1 else 0.0,
        "latency_mean_ms": fmean(latency_means) if latency_means else 0.0,
        "latency_std_ms": pstdev(latency_means) if len(latency_means) > 1 else 0.0,
    }


def _evaluate_window(events: list[dict], baseline: dict) -> dict:
    total = len(events)
    errors, latency_count, avg_latency = _event_values(events)
    error_rate = errors / total if total else 0.0
    error_threshold = max(
        MIN_ERROR_RATE,
        baseline["error_rate_mean"] + ERROR_RATE_SIGMA * max(baseline["error_rate_std"], ERROR_RATE_STD_FLOOR),
    )
    latency_threshold = max(
        MIN_MEAN_LATENCY_MS,
        baseline["latency_mean_ms"] + LATENCY_SIGMA * max(baseline["latency_std_ms"], LATENCY_STD_FLOOR_MS),
    )
    error_anomaly = total >= MIN_CURRENT_EVENTS and errors >= MIN_CURRENT_ERRORS and error_rate >= error_threshold
    latency_anomaly = total >= MIN_CURRENT_EVENTS and latency_count >= MIN_CURRENT_EVENTS and avg_latency >= latency_threshold
    return {
        "total": total,
        "errors": errors,
        "error_rate": error_rate,
        "avg_latency": avg_latency,
        "error_threshold": error_threshold,
        "latency_threshold": latency_threshold,
        "baseline_windows": baseline["windows"],
        "anomalous": error_anomaly or latency_anomaly,
    }


def detect_recent(window_minutes: int = 15, baseline_hours: int = BASELINE_LOOKBACK_HOURS) -> list[str]:
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=window_minutes)
    baseline_start = start - timedelta(hours=baseline_hours)
    events = [db.event_dict(row) for row in db.rows(
        "SELECT * FROM events WHERE timestamp >= ? ORDER BY timestamp",
        (baseline_start.isoformat(),),
    )]
    current_events = [event for event in events if datetime.fromisoformat(event["timestamp"]) >= start]
    if len(current_events) < MIN_CURRENT_EVENTS:
        return []

    counts = Counter(event["service"] for event in current_events)
    deployments = db.rows(
        "SELECT * FROM deployments WHERE timestamp >= ? ORDER BY timestamp DESC",
        ((now - timedelta(hours=2)).isoformat(),),
    )
    created = []
    for service, total in counts.items():
        service_events = [event for event in current_events if event["service"] == service]
        baseline = _baseline_for_service(events, service, start)
        result = _evaluate_window(service_events, baseline)
        if not result["anomalous"]:
            continue

        incident_id = f"inc-{service}-{start.strftime('%Y%m%d%H%M')}"
        if db.rows("SELECT id FROM incidents WHERE id=?", (incident_id,)):
            continue

        related = [deployment for deployment in deployments if deployment["service"] == service]
        deployed = related[0] if related else None
        severity = "critical" if result["error_rate"] >= 0.7 or result["errors"] >= 8 else "high"
        baseline_note = (
            f" Baseline: {baseline['windows']} active windows, "
            f"{baseline['error_rate_mean']:.0%} mean errors, "
            f"{baseline['latency_mean_ms']:.0f} ms mean latency."
            if baseline["windows"] else " No active historical baseline; cold-start safety floors applied."
        )
        summary = (
            f"{result['errors']} error events among {total} events ({result['error_rate']:.0%}); "
            f"mean observed latency {result['avg_latency']:.0f} ms. "
            f"Baseline-adjusted trigger levels: {result['error_threshold']:.0%} error rate or "
            f"{result['latency_threshold']:.0f} ms mean latency.{baseline_note}"
        )
        if deployed:
            summary += f" Version {deployed['version']} was deployed recently."
        db.execute(
            "INSERT INTO incidents(id,title,status,severity,service,started_at,detected_at,summary) VALUES(?,?,?,?,?,?,?,?)",
            (incident_id, f"Elevated errors on {service}", "investigating", severity, service,
             min(event["timestamp"] for event in service_events if event["severity"] in ("error", "critical"))
             if result["errors"] else start.isoformat(), now.isoformat(), summary),
        )
        evidence = sorted(
            service_events,
            key=lambda event: (event["severity"] not in ("error", "critical"), event["timestamp"]),
        )[:8]
        for index, event in enumerate(evidence):
            is_error = event["severity"] in ("error", "critical")
            db.execute(
                "INSERT INTO evidence VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (f"{incident_id}-ev-{index}", incident_id, "event", event["id"],
                 0.95 if is_error else 0.55,
                 "Error telemetry from the affected service." if is_error else "Nearby event in the incident window."),
            )
        if deployed:
            db.execute(
                "INSERT INTO evidence VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (f"{incident_id}-deploy", incident_id, "deployment", deployed["id"], 0.9,
                 "Recent deployment to the affected service; temporal association is not proof of causation."),
            )
        created.append(incident_id)
    return created
