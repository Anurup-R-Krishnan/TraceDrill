# TraceDrill SigNoz Asset Creation Guide

Run `make demo` or `make certification` with OTLP enabled first so SigNoz can discover the TraceDrill metrics and attributes. Then give the following prompts to an AI client connected to the SigNoz MCP server. Review every query and threshold before approval.

## Dashboards

> Confirm the TraceDrill metrics and services are sending data. Create exactly three dashboards named `TraceDrill Health`, `TraceDrill Agent Engineering`, and `TraceDrill Incident and Replay`. Use Query Builder v5. Health must show run count by outcome, run-duration p50/p95, contract violations by contract name, tool failures by tool name, and active alerts. Agent Engineering must show tool-duration p95, attempt counts by fault type, error types from spans/logs, evidence score, tokens, and recovery count. Incident and Replay must show failed operations, trace and log evidence, policy version, fault type, contract violations, and before/after run duration. Do not add run IDs, trace IDs, ticket IDs, prompts, or error messages as metric labels.

## Alerts

> Confirm the TraceDrill custom metrics exist, then create exactly four threshold alerts named `TraceDrill Contract Violation`, `TraceDrill Retry Storm`, `TraceDrill Tool Latency`, and `TraceDrill Failed Run Ratio`. Use short demo-safe evaluation windows. Contract Violation should fire when `tracedrill.contract.violation.count` is greater than 0. Retry Storm should fire when summed `tracedrill.tool.attempt.count` for failed attempts is greater than 2. Tool Latency should fire when p95 `tracedrill.tool.duration` is greater than 0.2 seconds. Failed Run Ratio should compare failed and total `tracedrill.run.count` and fire above 20 percent. Use only bounded labels such as scenario, outcome, policy_version, fault_type, contract_name, tool_name, and result. Do not create a notification channel unless I explicitly approve it.

After the assets are created and reviewed:

```bash
make signoz-verify
make signoz-export
make live-certification
```
