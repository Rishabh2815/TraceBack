# Live multi-service demo

Traceback runs with a small live checkout system so the investigator can observe service-to-service traffic instead of only seeded events.

```text
Browser / curl -> gateway:8001 -> inventory:8080
                           \----> payment:8080
Each service asynchronously emits correlated events to Traceback:8000/events
```

## Start it

```bash
docker compose up --build
```

Open `http://localhost:8002` for Traceback and `http://localhost:8001/health` for the gateway. The gateway calls inventory and payment for every checkout. All emitted events share a trace ID and are ingested by Traceback.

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

The shared `trace_id` lets you follow a request across service boundaries. Faults are request-scoped, so the next checkout is healthy.

## Endpoints

- Gateway: `GET /checkout`, `GET /health` (host port 8001).
- Inventory: internal `GET /check`, `GET /health`.
- Payment: internal `GET /charge`, `GET /health`.
- Traceback: `POST /events`, dashboard and API on host port 8002.

This is a local hackathon simulation, not production payment or inventory software. The small services use Python's standard library and send telemetry asynchronously so business requests continue if Traceback is temporarily unavailable.
