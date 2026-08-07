# Full Fault-Catalog Reliability Certification

TraceDrill Phase 5 adds a release-readiness gate that exercises every supported deterministic agent failure.

## Certification contract

For each fault, TraceDrill must prove all of the following:

1. Policy `v1` produces at least one reliability-contract violation.
2. The same scenario, seed and fault are replayed under policy `v3`.
3. The replay is linked to the original failed or violating run.
4. The hardened replay completes successfully.
5. All six reliability contracts pass after recovery.
6. At least one explicit recovery action is recorded.

## Policy v3 recovery controls

| Fault | Recovery control |
|---|---|
| Tool timeout | One attempt followed by cached customer lookup |
| Retry storm | Retry suppression followed by cached customer lookup |
| Malformed tool result | Schema failure followed by manual-review refund queue |
| Retrieval corruption | Low-evidence detection followed by pinned reviewed policy reference |
| Token-budget breach | Preflight budget guard selects a compact request before invocation |
| Downstream 500 | Notification is written to a deterministic outbox |

These controls are demo-safe examples, not universal production policies.

## Run locally

```bash
make certification
```

Or:

```bash
tracedrill \
  --database .tracedrill/certification.db \
  certify \
  --fault-policy v1 \
  --hardened-policy v3 \
  --output artifacts/certification
```

## Output

- `certification.json`: complete machine-readable report
- `index.html`: judge-facing scorecard
- `junit.xml`: CI test report
- `results.sarif`: code-scanning report
- `cases/*.json`: one evidence document per fault
- `manifest.json`: SHA-256 integrity metadata

The certification is deterministic application evidence. Live SigNoz trace, metric, log, dashboard, alert and MCP verification remain separate submission requirements.
