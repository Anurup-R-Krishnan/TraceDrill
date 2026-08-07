# Generated verification artifacts

`tracedrill-gate/` was generated from the packaged deterministic application with OTLP export disabled. It proves the baseline → timeout detection → policy-v2 replay behavior and contains JSON, JUnit, and SARIF reports.

It is **not** evidence that a live SigNoz instance received telemetry. Real Foundry, OTLP, dashboard, alert, and MCP verification must be generated on the team's Docker host and is tracked separately by `submission-doctor.json`.

## Phase 5 certification

`artifacts/certification/` is produced by `make certification` and contains the full six-fault detection-and-recovery scorecard. Unlike live SigNoz assets, this deterministic evidence can be reproduced in CI without Docker or external services.
