# SigNoz dashboard, alert, and MCP asset workflow

This workflow must run against the exact Foundry-installed SigNoz and MCP versions used for the hackathon demo. TraceDrill does not ship guessed dashboard or alert payloads.

## 1. Inspect the live MCP server

```bash
make signoz-inspect
```

This writes `.tracedrill/signoz-capabilities.json` and reports:

- negotiated MCP protocol version;
- SigNoz MCP server name/version;
- tool catalog;
- MCP resources exposed by the server.

The core investigation expects:

- `signoz_get_trace_details`;
- `signoz_search_logs`;
- `signoz_query_metrics`.

Asset automation expects:

- `signoz_list_dashboards`;
- `signoz_create_dashboard`;
- `signoz_list_alert_rules`;
- `signoz_create_alert`.

## 2. Snapshot the current schema instructions

```bash
make signoz-snapshot
```

The command reads the dashboard and alert instruction/example resources exposed by MCP and writes timestamped snapshots under `configs/signoz/resources/`. Review and commit those files so judges can see which schema guidance was used.

## 3. Generate real telemetry first

Run the healthy, timeout, and replay sequence:

```bash
make demo
```

Wait a few seconds for batch export. Confirm the following metrics exist in SigNoz:

- `tracedrill.run.count`
- `tracedrill.run.duration`
- `tracedrill.contract.violation.count`
- `tracedrill.tool.attempt.count`
- `tracedrill.tool.duration`

## 4. Build the dashboards

### TraceDrill Health

| Panel | Signal | Query intent |
|---|---|---|
| Successful run rate | Metrics | completed `tracedrill.run.count` divided by all runs |
| Throughput | Metrics | sum/rate of `tracedrill.run.count`, grouped by outcome |
| P50/P95 run duration | Metrics | histogram quantiles of `tracedrill.run.duration` |
| Contract violations | Metrics | sum/rate grouped by `contract_name` |
| Tool failure rate | Metrics | failed/error attempts divided by all attempts |
| Latest failed runs | Logs | `event=run_completed` and `outcome=failed` |

Variables: `scenario`, `policy_version`, `fault_type`, and time range.

### TraceDrill Agent Engineering

- operation latency from spans;
- p50/p95 tool duration;
- retry amplification by tool/fault;
- error taxonomy;
- evidence score distribution;
- recovery success.

### TraceDrill Incident and Replay

Use a textbox variable for run ID. Do not add run ID to metric labels.

- root workflow traces filtered by `tracedrill.run.id`;
- logs containing the same run ID;
- tool-attempt sequence;
- contract violation events;
- link to the TraceDrill comparison view for baseline/failure/replay values.

Name the dashboards exactly:

1. `TraceDrill Health`
2. `TraceDrill Agent Engineering`
3. `TraceDrill Incident and Replay`

## 5. Build the alerts

### TraceDrill Contract Violation

- Metric: `tracedrill.contract.violation.count`
- Condition: sum > 0
- Window: 1 minute
- Demo trigger: any fault profile

### TraceDrill Retry Storm

- Metric: `tracedrill.tool.attempt.count`
- Condition: failed/error customer-lookup attempts >= 3
- Window: 1 minute
- Demo trigger: `retry_storm` or `tool_timeout` under v1

### TraceDrill Tool Latency

- Metric: `tracedrill.tool.duration`
- Condition: p95 > 0.5 seconds
- Window: 2 minutes
- Demo trigger: `tool_timeout`

### TraceDrill Failed Run Ratio

- Metric: `tracedrill.run.count`
- Condition: failed / all > 0.20
- Window: 5 minutes

Use those exact names because `make signoz-verify` checks them.

## 6. Export or prepare reviewed JSON

You have two safe paths:

1. Build each asset in the SigNoz UI, validate it with seeded telemetry, then export the JSON.
2. Use the snapshotted MCP resource instructions to prepare a payload for `signoz_create_dashboard` or `signoz_create_alert`.

Put reviewed MCP-compatible dashboard payloads in `configs/dashboards/*.json` and alert-rule payloads in `configs/alerts/*.json`.

Do not put API keys in these files.

## 7. Apply reviewed assets

```bash
make signoz-apply
```

The command refuses to run when no JSON exists. It also checks required top-level fields and validates arguments using the live MCP tool schema before calling SigNoz.

## 8. Verify competition readiness

```bash
make signoz-verify
```

The verifier checks:

- required MCP tools;
- required TraceDrill metrics;
- the three exact dashboard names;
- the four exact alert names.

It exits non-zero until the environment is complete. Use the JSON output as a final demo-readiness artifact.

## 9. Validate the incident report

Run the timeout drill, wait for export, then call:

```bash
curl -sS -X POST http://localhost:8001/api/runs/RUN_ID/investigate | python -m json.tool
```

A competition-ready result must have:

- `status: completed`;
- verified trace or log evidence;
- matched run/trace identifiers;
- a failure marker such as `customer_lookup`, `tool_timeout`, or `ToolTimeoutError`;
- a direct SigNoz evidence URL when returned by MCP.

`insufficient_evidence` is a safe failure, not a successful demo result. Wait for OTLP export, inspect the integration endpoint, and retry.

## Phase 6 export workflow

The live MCP server is treated as the source of truth for dashboard and alert schemas.

```bash
make signoz-inspect
make signoz-snapshot
make signoz-guide
make signoz-verify
make signoz-export
```

`signoz-inspect` records tool input schemas. `signoz-snapshot` records instruction resources exposed by the live server. `signoz-guide` writes the exact creation prompts. After the assets are created and reviewed, `signoz-export` retrieves the full configurations through `signoz_get_dashboard` and `signoz_get_alert`, writes version-controlled JSON, and records checksums in `configs/signoz/live-export-manifest.json`.
