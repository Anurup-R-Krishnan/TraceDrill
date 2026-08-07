# Live SigNoz Certification

Local reliability certification proves that TraceDrill detects and recovers the six supported deterministic faults. Live certification proves that the same runs are actually exported through OTLP and can be recovered from the connected SigNoz instance.

## Pass conditions

A strict live report passes only when:

1. The local six-fault certification passes.
2. SigNoz MCP initializes and exposes trace, log, metric and asset tools.
3. All five required TraceDrill metrics are visible.
4. Metric-cardinality inspection finds no run IDs, trace IDs, ticket/customer identifiers, prompt content, document IDs or error messages as labels.
5. All three dashboards exist.
6. All four alert rules exist.
7. Every vulnerable fault run has matching trace and structured-log evidence.
8. Every hardened replay has matching trace and structured-log evidence and no telemetry-backed root-cause claim.
9. Alert history is present when strict alert-history mode is enabled.
10. The generated dossier checksums match its manifest.

## Commands

```bash
make signoz-up
make signoz-inspect
make signoz-guide
# Create/review the required assets through a connected MCP client.
make signoz-verify
make signoz-export
make live-certification
```

The strict CLI invocation is:

```bash
PYTHONPATH=apps/api/src python -m tracedrill.cli \
  --otel \
  --database .tracedrill/live-certification.db \
  certify-signoz \
  --require-alert-history \
  --output artifacts/live-signoz-certification
```

## Evidence boundary

TraceDrill fails closed. A run stored in SQLite does not count as SigNoz evidence. Trace and log checks are satisfied only by matching identifiers returned by the MCP server. Metrics are checked separately because run IDs are deliberately excluded from labels.
