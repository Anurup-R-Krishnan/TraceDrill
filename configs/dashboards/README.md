# SigNoz dashboards

Do not commit invented dashboard exports. Create these dashboards in the exact running SigNoz version and export their verified JSON here:

1. `health.json` — run success rate, throughput, p50/p95 duration, contract violations, tool failures.
2. `engineering.json` — operation latency, retry attempts, error types, evidence scores, recovery success.
3. `incident-replay.json` — selected run timeline, fault evidence, baseline/failure/replay comparisons.

The implementation emits all metrics and trace/log attributes needed by these panels. See `docs/signoz-assets.md` for query specifications.
