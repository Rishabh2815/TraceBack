# Traceback live traffic benchmark

- **Run:** 2026-12-04T20:12:10.529387+00:00 UTC
- **Environment:** local Docker Compose; synthetic data; one host; PostgreSQL
- **Profile:** 120 healthy requests, concurrency 10, 4 slow-payment injections, 4 payment-error injections.
- **Result:** PASS

## Observed results

- Healthy checkout success: 120/120
- Throughput: 81.62 requests/s (healthy batch wall time 1.47s)
- Healthy latency: p50 117.35 ms · p95 171.07 ms · p99 205.80 ms
- Correlated healthy traces: 120/120
- Injected payment failures returning gateway 502: 4/4
- Slow-payment faults with ≥1s observed latency: 4/4
- Telemetry event delta: 384 (expected at least 384)
- Services after run: gateway=healthy, inventory=healthy, payment=healthy

## Checks

- [x] traceback api healthy
- [x] gateway healthy
- [x] dependencies healthy before run
- [x] healthy requests returned 200
- [x] trace ids correlated across services
- [x] latency faults completed with expected delay
- [x] payment errors surfaced as gateway 502
- [x] telemetry ingested for each service call
- [x] analysis queue drained
- [x] no new jobs dead lettered
- [x] all demo services healthy after run
- [x] incidents available after traffic

## Resume-safe wording

> Load-tested a local three-service checkout demo with 120/120 successful healthy requests at 10 concurrent workers (81.62 req/s; p95 171 ms); validated 120/120 correlated traces, 4/4 injected payment failures surfacing as gateway 502s, and 384 ingested telemetry events. Synthetic local benchmark; not a production capacity or customer-impact claim.

These are measurements from one local synthetic run against this Compose setup. Keep the scope and workload in the resume bullet; rerun on the target environment before making a production-scale claim.

Reproduce with: `docker compose exec traceback python /app/scripts/benchmark_live.py --api http://localhost:8000 --gateway http://gateway:8080 --requests 120 --concurrency 10 --latency-faults 4 --error-faults 4`.

