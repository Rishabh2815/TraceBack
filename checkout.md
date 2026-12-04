# Checkout service runbook

## Elevated 5xx errors after deployment
1. Compare request error rate and p95 latency by service version.
2. Inspect failed trace IDs and identify the first failing dependency span.
3. If errors began after a release and the previous version is healthy, roll back using the deployment controller.
4. Verify the error rate returns to baseline before closing the incident.

## Upstream timeout and connection pool saturation
Check connection pool utilization, acquisition wait time, and upstream timeout counts. Compare configured pool size and request concurrency. Avoid increasing timeouts until you confirm whether requests are queued locally or failing at the upstream service.
