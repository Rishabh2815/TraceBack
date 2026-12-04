# Architecture and system design

## Requirements

The demo accepts telemetry, detects a service-level anomaly, links relevant change events and logs, and returns a report whose claims can be traced to evidence. It should be repeatable locally, tolerate duplicate delivery, and not block ingestion on model generation.

## Components

1. **Ingestion API:** validates bounded event batches and deployment records. IDs are caller-provided idempotency keys. Duplicate event submissions are acknowledged but not reinserted.
2. **Event store:** PostgreSQL with time and service indexes in Docker Compose; SQLite with WAL remains available for single-process local runs. Schema changes are tracked in ordered SQL migrations. A production telemetry platform may later add partitioning or a separate analytical store.
3. **Durable job queue:** telemetry and an analysis signal are committed in the same PostgreSQL transaction. One active analysis job coalesces bursts; writes during a running pass request a follow-up pass.
4. **Analysis worker:** a separate long-running process claims work using PostgreSQL row locks and leases, retries failures with capped exponential backoff, and marks exhausted jobs failed for operator inspection.
5. **Detector:** explainable event-count and error-rate thresholds with latency signals. A production system should use seasonality-aware baselines and alert deduplication.
6. **Evidence resolver:** retrieves source records for evidence IDs. Report generation receives structured source data and may not invent evidence IDs.
7. **Runbook retriever:** local keyword overlap ranker. Replace with hybrid lexical/vector retrieval, document versioning, and measured relevance when the corpus justifies it.
8. **Investigator:** deterministic local report by default; optional OpenAI-compatible JSON mode. It distinguishes correlation from causation and includes checks that could disprove the leading hypothesis.
9. **Dashboard:** polls the read API and presents status, evidence, and runbook snippets.

## Main data flow

```mermaid
flowchart LR
  S[Services / scenario generator] -->|events, deploys| API[FastAPI ingestion]
  API -->|event + job in one transaction| DB[(PostgreSQL event and incident store)]
  DB -->|lease / SKIP LOCKED| W[Analysis worker]
  W --> D[Anomaly detector]
  D -->|incident + evidence IDs| DB
  W --> R[Runbook retrieval]
  DB --> E[Evidence resolver]
  R --> I[Investigator]
  E --> I
  I --> DB
  DB --> UI[Incident dashboard]
```

## Durable job behavior

The `analysis_jobs` table is both the durable queue and transactional outbox. A partial unique index allows only one active telemetry-analysis job. New ingestion reuses that pending job; if analysis is already running, ingestion marks one follow-up pass. Claims expire after `JOB_LEASE_SECONDS`, so another worker can recover abandoned work. Failures retry with capped exponential backoff and become `failed` after five attempts. Delivery is at least once, so job handlers must remain idempotent.

`GET /ops/jobs/{id}` exposes job state and attempts without returning stored error details. Queue state totals are available through `/health` and `/ops/overview`.

## API and event contract

Every event has a stable ID, UTC timestamp, service/environment, kind, severity, message, optional trace ID, and typed attributes. Batches are bounded to 2,000 records. The ingestion response reports inserted and duplicate counts. In a production contract, add authentication, tenant identity, schema version, payload size limits, rate limits, and a durable accepted-event offset.

## Reliability and scaling path

- **At-least-once delivery:** stable IDs plus uniqueness constraints make retries safe.
- **Durable jobs:** event writes and queue signals share a transaction; leased jobs retry after errors and become reclaimable after worker crashes.
- **Horizontal scaling:** PostgreSQL is available for shared persistence, and API/worker processes can scale independently. Add tenant-aware indexes and row-level authorization before serving multiple organizations.
- **Hot/cold telemetry:** keep recent searchable events in a query-optimized store and age raw payloads into object storage with retention controls.
- **Backpressure:** enforce ingestion quotas, queue depth alarms, bounded worker concurrency, and dead-letter handling.
- **Model operations:** log prompt/model/index versions, latency, retries, token usage, and evaluation outcomes. Canary model changes and retain deterministic fallback.
- **Security:** redact secrets and personal data before persistence or model calls; isolate tenants; protect dashboard and API with auth; audit investigations.

## Key tradeoffs

The project favors a small dependency footprint and transparent logic over cloud scale. Keyword retrieval and thresholds are inspectable and make the demo reproducible, but will not handle complex language or seasonal traffic well. The optional model is a summarizer over selected evidence, not the detector or source of truth.
