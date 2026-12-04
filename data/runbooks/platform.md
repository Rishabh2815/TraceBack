# Platform on-call runbook

## Correlating a change with an incident
Use the incident start time to inspect deployments and configuration changes in the preceding 30 minutes. Temporal proximity is a lead, not proof. Compare the affected version with a healthy version and look for matching failures in traces.

## Missing or delayed telemetry
Check collector health, exporter queue depth, dropped spans, and clock skew. Mark conclusions as low confidence when telemetry is incomplete. Do not interpret missing data as a healthy service.
