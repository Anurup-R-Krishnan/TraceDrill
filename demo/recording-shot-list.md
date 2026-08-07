# Three-Minute Recording Shot List

## Before recording

- Run `make submission-doctor` and resolve every hard failure.
- Reset the TraceDrill database and set the dashboard time range to the last 15 minutes.
- Confirm MCP readiness and the required tools through `make signoz-inspect`.
- Keep the final judge evidence HTML open as the offline fallback.

## Required shots

1. **Product opening**: TraceDrill home screen and the one-click judge path.
2. **Healthy baseline**: completion, low latency, one attempt, zero violations.
3. **Injected timeout**: failed customer lookup, three attempts, contract violations.
4. **SigNoz alert**: the real contract-violation or timeout alert in firing state.
5. **Trace evidence**: root workflow, agent span, repeated customer lookup spans and timeout error.
6. **Correlated log**: matching `run_id` or `trace_id` and the sanitized timeout event.
7. **MCP report**: verified trace/log evidence and the bounded probable-cause statement.
8. **Recovered replay**: policy v3, one attempt, cached fallback and zero violations.
9. **Comparison**: latency, attempts and violations before versus after.
10. **Reproducibility**: repository showing `casting.yaml`, generated `casting.yaml.lock`, tests and judge bundle.

## Screenshots to retain

- `01-product-judge-path.png`
- `02-timeout-run.png`
- `03-signoz-alert-firing.png`
- `04-signoz-timeout-trace.png`
- `05-correlated-timeout-log.png`
- `06-mcp-verified-report.png`
- `07-replay-comparison.png`
- `08-submission-doctor-ready.png`

## Offline fallback

Open `artifacts/judge-demo/index.html`. It is self-contained and includes checksums, exact run IDs, contract outcomes and the replay comparison. It marks live SigNoz proof as pending unless both matching trace and log evidence were actually returned.
