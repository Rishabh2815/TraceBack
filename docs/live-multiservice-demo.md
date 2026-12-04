# Live multi-service demo

Traceback now ships with a small live checkout system so the incident investigator can observe real service-to-service traffic instead of only seeded events.

```text
Browser / curl -> gateway:8001 -> inventory:8080
                           \----> payment:8080
Each service asynchronously emits correlated events to Traceback:8000/events
```

## Start it

```bash
docker compose up --build
```

Open `http://localhost:8002` for Traceback and `http://localhost:8001/health` for the gateway. The gateway calls inventory and payment for every checkout. All emitted events share a trace ID, appear in Traceback's event store, and can be used by the existing detector and investigator.

## Run live traffic

PowerShell:

```powershell
1..10 | ForEach-Object { Invoke-RestMethod http://localhost:8001/checkout }
```

Bash:

```bash
for i in $(seq 1 10); do curl -s http://localhost:8001/checkout; echo; done
```

## Inject a fault

Simulate a slow payment dependency (1.2 seconds):

```bash
curl "http://localhost:8001/checkout?fault=payment_latency"
```

Simulate payment failures that bubble up through the gateway:

```bash
curl -i "http://localhost:8001/checkout?fault=payment_error"
```

Then open Traceback and review the payment and gateway events. Use the shared `trace_id` to follow one request across the service boundary. Faults are request-scoped and do not alter container state, so the next checkout is healthy.

## Service endpoints

- Gateway: `GET /checkout`, `GET /health` (published on port 8001).
- Inventory: internal `GET /check`, `GET /health`.
- Payment: internal `GET /charge`, `GET /health`.
- Traceback: `POST /events`, dashboard and API on port 8002.

This is a local hackathon simulation, not production payment or inventory software. The small services use Python's standard library and send telemetry asynchronously so the business request can continue if Traceback is temporarily unavailable.

## Run the evaluations and traffic benchmark

With Docker Compose running, the labeled smoke evaluation checks expected service diagnosis, change correlation, runbook retrieval, evidence references, and qualified causality language:

```bash
docker compose exec traceback python /app/scripts/run_eval.py http://localhost:8000
```

Run a reproducible live traffic profile:

```bash
docker compose exec traceback python /app/scripts/benchmark_live.py --api http://localhost:8000 --gateway http://gateway:8080 --requests 120 --concurrency 10 --latency-faults 4 --error-faults 4
```

The benchmark reports request rate, p50/p95/p99 latency, correlated traces, injected fault behavior, service health, and telemetry delivery. It writes `reports/benchmark_latest.json` and `reports/benchmark_latest.md`. Results are from synthetic traffic on one local Docker host with SQLite; they are not production capacity claims.