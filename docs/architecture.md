# Architecture and system design

## Requirements

The demo accepts telemetry, detects a service-level anomaly, links relevant change events and logs, and returns a report whose claims can be traced to evidence. It should be repeatable locally, tolerate duplicate delivery, and not block ingestion on model generation.

## Components

1. **Ingestion API:** validates bounded event batches and deployment records. IDs are caller-provided idempotency keys. Duplicate event submissions are acknowledged but not reinserted.
2. **Event store:** PostgreSQL with time and service indexes in Docker Compose; SQLite with WAL remains available for single-process local runs. Schema changes are tracked in ordered SQL migrations. A production telemetry platform may later add partitioning or a separate analytical store.
3. **Analysis worker:** currently invoked with FastAPI background tasks. Detection and report generation are separate functions so a durable queue can replace this execution mechanism.
4. **Detector:** explainable event-count and error-rate thresholds with latency signals. A production system should use seasonality-aware baselines and alert deduplication.
5. **Evidence resolver:** retrieves source records for evidence IDs. Report generation receives structured source data and may not invent evidence IDs.
6. **Runbook retriever:** local keyword overlap ranker. Replace with hybrid lexical/vector retrieval, document versioning, and measured relevance when the corpus justifies it.
7. **Investigator:** deterministic local report by default; optional OpenAI-compatible JSON mode. It distinguishes correlation from causation and includes checks that could disprove the leading hypothesis.
8. **Dashboard:** polls the read API and presents status, evidence, and runbook snippets.

## Main data flow

```mermaid
flowchart LR
  S[Services / scenario generator] -->|events, deploys| API[FastAPI ingestion]
  API --> DB[(SQLite event and incident store)]
  API -. enqueue analysis .-> W[Analysis worker]
  W --> D[Anomaly detector]
  D -->|incident + evidence IDs| DB
  W --> R[Runbook retrieval]
  DB --> E[Evidence resolver]
  R --> I[Investigator]
  E --> I
  I --> DB
  DB --> UI[Incident dashboard]
```

## API and event contract

Every event has a stable ID, UTC timestamp, service/environment, kind, severity, message, optional trace ID, and typed attributes. Batches are bounded to 2,000 records. The ingestion response reports inserted and duplicate counts. In a production contract, add authentication, tenant identity, schema version, payload size limits, rate limits, and a durable accepted-event offset.

## Reliability and scaling path

- **At-least-once delivery:** stable IDs plus uniqueness constraints make retries safe.
- **Durable jobs:** replace in-process background work with a queue and an outbox transaction to avoid lost analysis after process restart.
- **Horizontal scaling:** PostgreSQL is now available for shared persistence. Run API replicas independently from workers after the durable queue is in place; add tenant-aware indexes and row-level authorization before serving multiple organizations.
- **Hot/cold telemetry:** keep recent searchable events in a query-optimized store and age raw payloads into object storage with retention controls.
- **Backpressure:** enforce ingestion quotas, queue depth alarms, bounded worker concurrency, and dead-letter handling.
- **Model operations:** log prompt/model/index versions, latency, retries, token usage, and evaluation outcomes. Canary model changes and retain deterministic fallback.
- **Security:** redact secrets and personal data before persistence or model calls; isolate tenants; protect dashboard and API with auth; audit investigations.

## Key tradeoffs

The project favors a small dependency footprint and transparent logic over cloud scale. Keyword retrieval and thresholds are inspectable and make the demo reproducible, but will not handle complex language or seasonal traffic well. The optional model is a summarizer over selected evidence, not the detector or source of truth.
