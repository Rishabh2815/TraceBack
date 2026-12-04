# Production foundation validation

- **Branch:** `production/postgres-foundation`
- **Code commit:** `5604efe2050a875f9d0d945dc58271ec459508ca`
- **Run date:** 2026-12-04 UTC
- **Environment:** isolated Docker Compose project, PostgreSQL 16, one local host, synthetic data
- **Scope:** integration and traffic checks for the PostgreSQL migration and durable analysis queue. This is not a production capacity test.

## Results

| Check | Result | Evidence |
|---|---|---|
| Compose image build and service startup | PASS | PostgreSQL, API, worker, gateway, inventory, and payment containers healthy |
| Python source compilation | PASS | `python -m compileall -q app scripts` |
| Labeled incident evaluation | PASS | 5/5 checks: service match, change diagnosis, runbook retrieval, evidence resolution, qualified causality |
| Healthy checkout traffic | PASS | 120/120 successful at concurrency 10; 81.62 requests/s; p50 117.35 ms, p95 171.07 ms, p99 205.80 ms |
| Trace correlation | PASS | 120/120 healthy checkouts returned correlated trace IDs |
| Fault injection | PASS | 4/4 slow-payment faults observed; 4/4 payment errors surfaced as gateway 502 |
| Telemetry ingestion | PASS | 384/384 expected events persisted across the three services |
| Queue processing | PASS | Queue drained; 0 queued, processing, retry, or failed jobs after the benchmark |
| Worker retry and dead-letter | PASS | One deliberately invalid job retried five attempts and reached `failed`; the disposable test row was then removed |
| Duplicate delivery | PASS | Repeated event ID inserted once; second request reported one duplicate; analysis job succeeded |
| PostgreSQL restart persistence | PASS | API recovered; the synthetic event remained in PostgreSQL; migrations 1 and 2 remained applied |

The worker log showed successful job completions and no retry or failure entries during the traffic run.

The repository has no separate pytest or unittest suite yet; this validation uses the checked-in incident evaluation and traffic benchmark plus targeted queue integration checks.

## Resume-safe wording

> Built a PostgreSQL-backed incident-analysis queue with transactional event ingestion, leased worker claims, and retries; validated a local three-service demo at 81.62 requests/s with 120/120 successful checkouts, 120 correlated traces, and 384 telemetry events. Synthetic single-host benchmark; not a production capacity claim.

See `benchmark_latest.md` and `benchmark_latest.json` for the detailed traffic profile, and `evaluation_latest.json` for the labeled diagnosis checks.

