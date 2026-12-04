# Evaluation plan

Evaluation is an explicit dataset and repeatable run, not a claim based on a single demo. The starter labels live in `data/eval/cases.json`.

## Metrics

| Layer | Metric | Interpretation |
|---|---|---|
| Detection | Precision, recall, F1 | Incident windows versus labeled expected incidents |
| Timeliness | Time to detect | Scenario onset to incident creation |
| Diagnosis | Top-1 and top-3 cause accuracy | Whether the labeled cause is ranked in hypotheses |
| Retrieval | Recall@3 / MRR | Whether relevant runbook section appears near the top |
| Operations | p50/p95 end-to-end latency | Ingestion response and full investigation separately |
| Cost | Cost per investigation | Model and retrieval expense, zero for deterministic mode |
| Safety | Evidence support rate | Fraction of report claims linked to valid source IDs |
| Robustness | Abstention quality | Correct low-confidence behavior on incomplete telemetry |

## Run protocol

1. Reset the local database before a clean run.
2. Execute each labeled scenario multiple times with fixed inputs.
3. Save scenario ID, event IDs, detector output, retrieved chunks, report, and component timings.
4. Compare each output to labels; inspect false positives and false negatives by category.
5. Change one detector, retrieval, or prompt variable at a time and compare to the baseline.

Do not claim calibrated confidence based on a model's self-reported score. The current `confidence` is a qualitative label. Expand the set with normal/noisy periods, pre-existing incidents, unrelated deploys, missing collector data, and dependency failures before making quality claims.

## Starter expected outcomes

- `bad-deploy-v1`: detect checkout, surface the deploy and timeout events, retrieve checkout deployment guidance, and label deployment causality as a hypothesis.
- `telemetry-gap-v1`: planned test; expected behavior is abstention or low confidence rather than a fabricated root cause. The scenario generator for this case is not implemented yet.
