# Traceback

Traceback is a local-first AI/ML incident investigator. It ingests service events, detects error and latency spikes, correlates them with deployments, retrieves runbook guidance, and produces an evidence-linked incident report. The demo runs in deterministic mode and requires no API key.

## Repository layout

| Path | Contents |
|---|---|
| `app/` | Traceback API, incident analysis, durable queue worker, persistence, and dashboard assets |
| `services/` | Demo inventory and payment services used by the live checkout topology |
| `data/runbooks/` | Operational guidance retrieved during investigations |
| `data/eval/` | Labeled cases for the incident evaluation |
| `migrations/` | Versioned database and job queue schema migrations |
| `scripts/` | Evaluation and live traffic benchmark commands |
| `reports/` | Latest generated evaluation, benchmark, and production-foundation validation results |
| `docs/` | Architecture, evaluation, demo, and roadmap documentation |
| Repository root | Docker Compose, container, Python, and Vercel configuration files kept where their tools expect them |

## Start

Requirements: Docker Desktop with Compose.

```bash
docker compose up --build
```

Open [http://localhost:8002](http://localhost:8002). Click **Run bad deploy scenario** to generate telemetry, detect the incident, and inspect its evidence and report. The API docs are at `/docs`.

To run without Docker, provision PostgreSQL and set `DATABASE_URL` in both the API and worker environments:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

In a second terminal, start the job worker:

```bash
python -m app.worker_runner
```

## What is implemented

- Event and deployment ingestion with stable IDs and duplicate-safe writes.
- PostgreSQL persistence in all environments, with schema changes applied through versioned SQL migrations.
- A PostgreSQL-backed durable job queue with at-least-once processing, leases, retries, and a separate worker process.
- Rolling baseline detection, deploy correlation, and evidence selection.
- Keyword runbook retrieval with a lightweight local TF-IDF style ranker; no embedding service required.
- Deterministic investigator with an optional OpenAI-compatible API mode.
- Incident dashboard, timeline, evidence links, confidence labels, and counter-checks.
- Seeded fault scenario and a small labeled evaluation set.

## Architecture

```text
scenario generator -> POST /events and /deployments -> FastAPI -- transaction --> PostgreSQL
                                                                                  |                         |
                                                                                  |                     durable jobs
                                                                                  |                         v
                                                                                  +--------------------> worker
                                                            -> anomaly windows
                                                            -> deploy correlation
                                                            -> runbook retrieval
                                                            -> investigation report
                                                            -> dashboard/API
```

The API writes telemetry and its analysis job in one transaction, then returns 202 Accepted. The worker claims jobs with leases, retries failures with backoff, and reclaims work after a crash. PostgreSQL is the Compose store and is required for all runs.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | Compose PostgreSQL | Required PostgreSQL connection string outside Compose |
| `WORKER_POLL_INTERVAL_SECONDS` | `0.5` | Worker idle polling interval |
| `JOB_LEASE_SECONDS` | `300` | Time before an abandoned job can be reclaimed |
| `INVESTIGATOR_MODE` | `mock` | `mock` or `openai` |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible endpoint |
| `OPENAI_API_KEY` | unset | API key for optional model mode |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name for optional mode |

The mock investigator is deterministic and cites only retrieved evidence. The optional model mode returns to deterministic output if credentials or the provider call fail. Treat model-generated confidence as a qualitative label, not a calibrated probability.

## API quick reference

- `POST /events` — accept one event or an `{"events": [...]}` batch and queue analysis.
- `GET /ops/jobs/{id}` — inspect a queued analysis or investigation job.
- `POST /deployments` — record a deploy.
- `GET /incidents` — list detected incidents.
- `GET /incidents/{id}` — incident, evidence, report, and timeline.
- `POST /incidents/{id}/investigate` — regenerate its report.
- `POST /demo/scenarios/bad-deploy/trigger` — seed and analyze a known incident.
- `GET /health` — liveness and storage status.

See `docs/architecture.md`, `docs/evaluation.md`, and `docs/roadmap.md` for design details and extension points.

## Run the evaluations and traffic benchmark

With Docker Compose running, execute the labeled incident evaluation:

```bash
docker compose exec traceback python /app/scripts/run_eval.py http://localhost:8000
```

It checks the expected service diagnosis, change correlation, runbook retrieval, evidence references, and qualified causality language. This is a single-case smoke evaluation, not a statistical benchmark.

Run a live traffic profile and save the measured results to `reports/`:

```bash
docker compose exec traceback python /app/scripts/benchmark_live.py --api http://localhost:8000 --gateway http://gateway:8080 --requests 120 --concurrency 10 --latency-faults 4 --error-faults 4
```

The benchmark measures synthetic local traffic on one Docker host with PostgreSQL; it does not establish production capacity.

The latest run and queue checks are recorded in [the production-foundation validation report](reports/production_foundation_validation.md): 120/120 successful healthy checkouts, 81.62 requests/s, 120 correlated traces, 384 telemetry events, and a drained queue. The report also records the PostgreSQL restart, duplicate-delivery, retry, and labeled-evaluation checks.
## Deploying to Vercel with Neon PostgreSQL

TraceBack requires persistent PostgreSQL on Vercel; it will not silently fall back to temporary SQLite. The project supports the connected Neon Marketplace integration:

1. In Vercel, open the TraceBack project and confirm the Neon PostgreSQL integration is connected for the **Production** environment.
2. Ensure the integration exposes one of `DATABASE_URL`, `POSTGRES_URL`, `POSTGRES_PRISMA_URL`, or `DATABASE_URL_UNPOOLED`. TraceBack detects these connection variables automatically.
3. Redeploy the project. TraceBack applies the checked-in schema migrations on startup.
4. Verify `GET /ops/overview` reports `"storage": "postgres"` and `GET /incidents` returns the deployment's incident list.

The Neon database is separate from the local Docker PostgreSQL volume, so local incidents do not appear on Vercel unless they are imported or generated there. The Vercel Function queues analysis jobs but does not run the long-lived worker; deploy `python -m app.worker_runner` as a separate always-on service with the same PostgreSQL connection. See [VERCEL_DEPLOYMENT.md](VERCEL_DEPLOYMENT.md) for migration and SQLite import details.


## Live multi-service incident demo

The Compose stack also runs a gateway, inventory service, and payment service. Start everything with `docker compose up --build`, then open the dashboard at `http://localhost:8002` and the gateway at `http://localhost:8001`.

Generate a healthy checkout with `curl http://localhost:8001/checkout`. Inject a slow payment dependency with `curl "http://localhost:8001/checkout?fault=payment_latency"`, or simulate payment errors with `curl -i "http://localhost:8001/checkout?fault=payment_error"`. Services emit correlated events asynchronously to Traceback, carrying a shared trace ID across the request. See [docs/live-multiservice-demo.md](docs/live-multiservice-demo.md) for the topology and commands.
