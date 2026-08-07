# Submission and Release Procedure

TraceDrill separates three kinds of evidence so the submission never confuses a deterministic local result with a live SigNoz result.

## 1. Deterministic product evidence

```bash
make test
make reliability-gate
make judge-demo-local
```

This proves that the healthy baseline passes, the selected failure is detected, and the same scenario and seed recover under hardened policy v3. It does **not** prove that telemetry reached SigNoz.

## 2. Live SigNoz evidence

Start the Foundry installation and TraceDrill with OTLP enabled. Create a SigNoz service-account key and place it only in `.env`.

```bash
make signoz-up
make signoz-inspect
make app-up
make judge-demo-live
make signoz-verify
```

The live judge bundle succeeds only when the failed run has matching trace and log evidence returned through SigNoz MCP. Metrics are supporting evidence because run IDs are intentionally excluded from metric labels.

## 3. Dashboard and alert evidence

Create and validate the required assets in the exact installed SigNoz version:

- `TraceDrill Health`
- `TraceDrill Incident and Replay`
- `TraceDrill Contract Violation`
- `TraceDrill Tool Timeout`

Export or snapshot the reviewed JSON into `configs/dashboards/` and `configs/alerts/`. Do not commit guessed schemas.

## 4. Capture assets

Follow `demo/recording-shot-list.md`. Store final images under `docs/screenshots/`. Keep large video files outside Git unless the submission explicitly requires them in the repository.

## 5. Strict release

```bash
make submission-doctor
make release
```

`make release` refuses to package the submission when the Foundry lockfile, verified dashboard/alert exports, live judge evidence, or other hard checks are missing. The generated archive and checksum are written to `release/`.

## 6. Final verification

Extract the release archive on a clean machine and run:

```bash
cp .env.example .env
./scripts/setup-local.sh
make test
make reliability-gate
```

Then verify the Foundry and live SigNoz steps on the demonstration machine. Never claim a dashboard, alert, MCP result, or performance improvement that was not captured from the final version.

## Phase 6 strict live proof

Before `make release`, the repository must contain both deterministic and live evidence:

- `artifacts/certification/manifest.json`
- `artifacts/judge-demo/manifest.json` with matching SigNoz trace/log evidence
- `artifacts/live-signoz-certification/manifest.json` with every check passing
- `artifacts/signoz-verification.json`
- `configs/signoz/live-export-manifest.json`
- the dashboard and alert JSON files referenced by the export manifest
- the Foundry-generated `casting.yaml.lock`

Use `make finalize-live` on the connected demonstration machine. It will stop before packaging when any required proof is missing.
