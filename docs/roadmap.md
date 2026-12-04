# Roadmap

## Current portfolio MVP

- [x] Ingestion APIs and duplicate-safe event storage
- [x] Seeded bad deployment demo
- [x] Explainable threshold detector with deployment correlation
- [x] Evidence-linked report and local runbook retrieval
- [x] Dashboard and Docker Compose packaging
- [x] Architecture and evaluation notes
- [x] PostgreSQL Compose service with persistent volume
- [x] Versioned, startup-applied SQL migrations
- [x] Transactional PostgreSQL analysis queue with job leases, retries, and an independent worker process

## Next increments

1. Add normal traffic and multiple fault scenarios, including dependency failures and collector gaps.
2. Build a replay-based evaluator that reports detector and retrieval metrics from the labeled set.
3. Add service dependency graph and trace-span visualization.
4. Add authentication, tenant isolation, retention, and audit logging before multi-team use.
5. Add OpenTelemetry SDK instrumentation to demo services and a collector container.
6. Add model/prompt/index versioning, token and latency telemetry, and report diff view.
