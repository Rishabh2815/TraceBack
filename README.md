# Traceback

Traceback is a local-first AI/ML incident investigator. It ingests service events, detects error and latency spikes, correlates them with deployments, retrieves runbook guidance, and produces an evidence-linked incident report. The demo runs in deterministic mode and requires no API key.

## Repository layout

| Path | Contents |
|---|---|
| `app/` | Traceback API, incident analysis, persistence, and dashboard assets |
| `services/` | Demo inventory and payment services used by the live checkout topology |
| `data/runbooks/` | Operational guidance retrieved during investigations |
| `data/eval/` | Labeled cases for the incident evaluation |
| `migrations/` | Versioned database schema migrations |
| `scripts/` | Evaluation and live traffic benchmark commands |
| `reports/` | Latest generated evaluation and benchmark results |
| `docs/` | Architecture, evaluation, demo, and roadmap documentation |
| Repository root | Docker Compose, container, Python, and Vercel configuration files kept where their tools expect them |

## Start

Requirements: Docker Desktop with Compose.

```bash
docker compose up --build
```

Open [http://localhost:8002](http://localhost:8002). Click **Run bad deploy scenario** to generate telemetry, detect the incident, and inspect its evidence and report. The API docs are at `/docs`.

To run without Docker:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## What is implemented

- Event and deployment ingestion with stable IDs and duplicate-safe writes.
- PostgreSQL persistence in Docker Compose, with SQLite available for lightweight local runs; schema changes are applied through versioned SQL migrations.
- A background task pipeline for detection and report generation.
- Rolling baseline detection, deploy correlation, and evidence selection.
- Keyword runbook retrieval with a lightweight local TF-IDF style ranker; no embedding service required.
- Deterministic investigator with an optional OpenAI-compatible API mode.
- Incident dashboard, timeline, evidence links, confidence labels, and counter-checks.
- Seeded fault scenario and a small labeled evaluation set.

## Architecture

```text
scenario generator -> POST /events and /deployments -> FastAPI -> PostgreSQL (SQLite fallback)
                                                       |
                                                       +-> detection worker
                                                            -> anomaly windows
                                                            -> deploy correlation
                                                            -> runbook retrieval
                                                            -> investigation report
                                                            -> dashboard/API
```

The API acknowledges ingestion before analysis. Analysis still runs through FastAPI background tasks; durable job processing and independent workers are the next reliability milestone. SQLite remains available for lightweight single-process runs.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | Compose PostgreSQL | PostgreSQL connection string; set this for hosted deployments |
| `DATABASE_PATH` | `./data/traceback.db` | SQLite database path when `DATABASE_URL` is unset |
| `INVESTIGATOR_MODE` | `mock` | `mock` or `openai` |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible endpoint |
| `OPENAI_API_KEY` | unset | API key for optional model mode |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name for optional mode |

The mock investigator is deterministic and cites only retrieved evidence. The optional model mode returns to deterministic output if credentials or the provider call fail. Treat model-generated confidence as a qualitative label, not a calibrated probability.

## API quick reference

- `POST /events` — ingest one event or an `{"events": [...]}` batch.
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

The benchmark measures synthetic local traffic on one Docker host with SQLite; it does not establish production capacity.
## Deploying to Vercel

See [VERCEL_DEPLOYMENT.md](VERCEL_DEPLOYMENT.md) for the Vercel setup, PostgreSQL configuration, and deployment steps.


## Live multi-service incident demo

The Compose stack also runs a gateway, inventory service, and payment service. Start everything with `docker compose up --build`, then open the dashboard at `http://localhost:8002` and the gateway at `http://localhost:8001`.

Generate a healthy checkout with `curl http://localhost:8001/checkout`. Inject a slow payment dependency with `curl "http://localhost:8001/checkout?fault=payment_latency"`, or simulate payment errors with `curl -i "http://localhost:8001/checkout?fault=payment_error"`. Services emit correlated events asynchronously to Traceback, carrying a shared trace ID across the request. See [docs/live-multiservice-demo.md](docs/live-multiservice-demo.md) for the topology and commands.
