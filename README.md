# Traceback

Traceback is a local-first AI/ML incident investigator. It ingests service events, detects error and latency spikes, correlates them with deployments, retrieves runbook guidance, and produces an evidence-linked incident report. The demo runs in deterministic mode and requires no API key.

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
- SQLite persistence for a portable demo; the schema is isolated so it can be moved to PostgreSQL.
- A background task pipeline for detection and report generation.
- Rolling baseline detection, deploy correlation, and evidence selection.
- Keyword runbook retrieval with a lightweight local TF-IDF style ranker; no embedding service required.
- Deterministic investigator with an optional OpenAI-compatible API mode.
- Incident dashboard, timeline, evidence links, confidence labels, and counter-checks.
- Seeded fault scenario and a small labeled evaluation set.

## Architecture

```text
scenario generator -> POST /events and /deployments -> FastAPI -> SQLite
                                                       |
                                                       +-> detection worker
                                                            -> anomaly windows
                                                            -> deploy correlation
                                                            -> runbook retrieval
                                                            -> investigation report
                                                            -> dashboard/API
```

The API acknowledges ingestion before analysis. The demo uses an in-process worker to keep setup simple; `worker.py` contains the job boundary for moving to Redis/Celery or a managed queue. SQLite is suitable for the single-user demo, not a multi-replica deployment.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_PATH` | `./data/traceback.db` | SQLite database path |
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

## Run the starter evaluation

With the API running and a clean local database, use:

```bash
python scripts/run_eval.py http://localhost:8002
```

It triggers the known-answer scenario and checks service detection, diagnosis wording, runbook retrieval, evidence references, and qualified causality language. This is a smoke evaluation, not a statistically meaningful benchmark.

Run the live traffic benchmark with python scripts/benchmark_live.py --api http://localhost:8002 --gateway http://localhost:8001 --requests 120 --concurrency 10 --latency-faults 4 --error-faults 4. The measured results are saved under eports/; they describe synthetic local traffic, not production capacity.

## Deploying to Vercel

See [VERCEL_DEPLOYMENT.md](VERCEL_DEPLOYMENT.md) for the Vercel setup, PostgreSQL configuration, and deployment steps.


## Live multi-service incident demo

The Compose stack also runs a gateway, inventory service, and payment service. Start everything with `docker compose up --build`, then open the dashboard at `http://localhost:8002` and the gateway at `http://localhost:8001`.

Generate a healthy checkout with `curl http://localhost:8001/checkout`. Inject a slow payment dependency with `curl "http://localhost:8001/checkout?fault=payment_latency"`, or simulate payment errors with `curl -i "http://localhost:8001/checkout?fault=payment_error"`. Services emit correlated events asynchronously to Traceback, carrying a shared trace ID across the request. See [docs/live-multiservice-demo.md](docs/live-multiservice-demo.md) for the topology and commands.
