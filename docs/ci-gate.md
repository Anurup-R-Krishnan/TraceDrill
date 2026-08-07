# TraceDrill reliability gate

## Purpose

The gate turns the central hackathon demonstration into a repeatable engineering check. It does not treat an injected failure as a CI failure by itself. Instead, it verifies the complete reliability claim:

1. the healthy baseline passes;
2. the controlled fault is observable through failed contracts;
3. the fixed replay uses the same scenario and seed;
4. the replay links to the failed run;
5. the replay completes with no contract violations.

## Local command

```bash
tracedrill --database .tracedrill/gate.db gate \
  --fault tool_timeout \
  --fault-policy v1 \
  --fixed-policy v3 \
  --output artifacts/tracedrill-gate
```

OTLP is disabled by default for portable CI. Add `--otel` only when an OTLP collector is available. The same application code, faults, contracts, and replay logic are used in both modes.

## Output contract

| File | Consumer | Meaning |
|---|---|---|
| `gate.json` | reviewers/scripts | complete gate checks, run records and comparison |
| `junit.xml` | CI test reporter | six gate invariants represented as test cases |
| `results.sarif` | GitHub code scanning | expected fault violations as warnings; unrecovered replay violations as errors |
| `runs/baseline.json` | audit/demo | healthy run evidence |
| `runs/fault.json` | audit/demo | injected-failure evidence |
| `runs/replay.json` | audit/demo | fixed replay evidence |

The CLI returns exit code `0` only when every gate invariant passes.

## GitHub Actions

`.github/workflows/reliability-gate.yml`:

- installs the API package;
- executes the deterministic timeout gate;
- uploads the complete evidence directory;
- uploads SARIF through GitHub's CodeQL action.

The workflow intentionally does not start SigNoz. Its job is to protect deterministic product behavior. The separate Foundry/SigNoz clean-clone and telemetry validation remain mandatory before submission.

## Interpreting SARIF

Contract violations in the deliberately faulty run are warnings because they prove detection. Contract violations remaining in the replay are errors because recovery failed. A passing gate can therefore contain warning-level findings while still returning success.

## Full fault-catalog certification

The single-fault gate is intentionally fast. Before release, run the complete catalog:

```bash
make certification
```

This produces a 13-test JUnit suite: one healthy-baseline check plus detection and recovery checks for each of the six supported faults. See [`reliability-certification.md`](reliability-certification.md).
