<div align="center">

# ⚙️ TraceDrill

### Deterministic fault injection and incident replay for tool-using agents

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](apps/api/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?style=for-the-badge&logo=fastapi&logoColor=white)](apps/api/)
[![React](https://img.shields.io/badge/React-workbench-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)](apps/web/)
[![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-OTLP-425CC7?style=for-the-badge)](docs/telemetry.md)
[![SigNoz](https://img.shields.io/badge/SigNoz-observability-EF6C00?style=for-the-badge)](docs/live-certification.md)
[![Docker](https://img.shields.io/badge/Docker-supported-2496ED?style=for-the-badge&logo=docker&logoColor=white)](docker-compose.app.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-D22128?style=for-the-badge)](LICENSE)

<p>
  <a href="#what-it-verifies">Contracts</a> ·
  <a href="#quick-start">Quickstart</a> ·
  <a href="#run-the-deterministic-certification">Certification</a> ·
  <a href="#limitations">Boundaries</a>
</p>

</div>

Deterministic fault injection and incident replay for tool-using agents.

| | |
|---|---|
| Project period | July 2026 |
| Status | Deterministic certification passes locally; live SigNoz certification requires a connected Foundry host |
| Stack | Python, FastAPI, React, TypeScript, OpenTelemetry, SigNoz, SQLite, Docker |

TraceDrill runs a healthy baseline, injects a controlled failure, records the resulting telemetry, and replays the same scenario and seed under a hardened policy. The comparison shows whether the failure was detected and whether the recovery changed the outcome.

## What it verifies

- Six deterministic fault profiles covering timeouts, retries, malformed results, retrieval corruption, token limits, and downstream failures.
- Six reliability contracts for completion, attempts, latency, token use, evidence quality, and error containment.
- Linked baseline, fault, and replay runs with the same scenario and seed.
- JSON, JUnit, SARIF, and HTML evidence bundles with SHA-256 manifests.
- OpenTelemetry traces, metrics, and structured logs exported through OTLP HTTP.
- SigNoz investigation that fails closed when trace or log evidence cannot be matched to the selected run.

## Demonstration flow

```text
healthy baseline
      |
controlled fault under policy v1
      |
contract violations and telemetry
      |
evidence lookup through SigNoz MCP
      |
same scenario and seed under policy v3
      |
before and after comparison
```

The repository includes deterministic evidence for all six fault profiles. That evidence does not stand in for a connected SigNoz run. Live trace, log, dashboard, and alert checks are kept behind a separate certification command.

## Architecture

```mermaid
flowchart LR
    UI[React workbench] --> API[FastAPI]
    API --> RUN[Scenario runner]
    RUN --> AGENT[Support workflow]
    AGENT --> TOOLS[Retrieval and tools]
    RUN --> CONTRACTS[Contract evaluator]
    RUN --> DB[(SQLite)]
    API -. OTLP HTTP .-> COL[OpenTelemetry collector]
    COL --> SIGNOZ[SigNoz]
    API --> MCP[SigNoz MCP]
    MCP --> SIGNOZ
```

The default workload is a synthetic duplicate-charge support case. The model adapter is scripted, so the core drill is repeatable and does not need a paid API or internet access.

## Repository map

```text
apps/api/                 FastAPI service, runner, contracts, reports, CLI
apps/web/                 React and Vite workbench
configs/scenarios/        Scenario and fault definitions
configs/signoz/           Reviewed SigNoz schemas and asset manifest
docs/                     Architecture, telemetry, certification, operations
scripts/                  Setup, verification, evidence, and release tools
artifacts/certification/  Checked-in deterministic certification evidence
```

## Quick start

Requirements: Python 3.11 or newer and Node.js 22 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e 'apps/api[dev]'
npm ci --prefix apps/web
```

Start the API and web workbench in separate terminals:

```bash
make api-dev
make web-dev
```

Open `http://localhost:5173`. The API documentation is available at `http://localhost:8001/docs`.

## Run the deterministic certification

```bash
make test
make reliability-gate
make certification
npm run build --prefix apps/web
```

`make certification` runs every fault under policy v1 and replays it under policy v3. A passing run writes:

- `certification.json` with the complete result;
- `junit.xml` for test reporting;
- `results.sarif` for code scanning;
- one JSON record per fault;
- `manifest.json` with evidence hashes.

The checked-in deterministic result is six faults detected and six recovered. It records nine contract violations before hardening and zero after hardening. Re-run the command to verify those values on the current revision.

## Run with SigNoz

TraceDrill expects the official SigNoz Foundry installation rather than a bundled observability stack.

```bash
cp .env.example .env
./scripts/bootstrap-signoz.sh
```

Add a local SigNoz service-account key to `.env`, then start the application:

```bash
docker compose -f docker-compose.app.yml up --build
```

The connected-host sequence is:

```bash
make signoz-inspect
make signoz-snapshot
make signoz-verify
make live-certification
```

Live certification requires matching trace and structured-log evidence for each vulnerable run and hardened replay. It also checks the expected metrics, dashboards, alerts, and metric-label cardinality. Missing or incompatible evidence produces an explicit incomplete result.

See [live certification](docs/live-certification.md) and [SigNoz assets](docs/signoz-assets.md) for the connected setup.

## Scenario and policy model

Faults are allowlisted behaviors declared in YAML. The API does not accept shell commands or executable fault payloads.

| Fault | Injection point | Deterministic effect |
|---|---|---|
| `tool_timeout` | customer lookup | exceeds the configured timeout |
| `retry_storm` | customer lookup | fails the configured attempts |
| `malformed_tool_result` | refund policy | returns schema-invalid content |
| `retrieval_corruption` | retrieval | returns irrelevant evidence |
| `token_budget_breach` | scripted model | exceeds the token contract |
| `downstream_500` | notification | raises a synthetic downstream error |

Policy v1 exposes the failure. Policy v2 is a narrow timeout recovery. Policy v3 adds the fault-specific controls used by the full certification.

## Evidence model

An incident report is only marked complete when returned SigNoz trace or log evidence matches the run or trace identifier and contains a failure marker. The local SQLite record is not treated as observability proof. The result is `insufficient_evidence` when matching data is absent and `unavailable` when the MCP connection cannot be established.

Raw prompts, completions, retrieved documents, customer data, and tool payloads are not exported. Run IDs and trace IDs are excluded from metric labels.

## Continuous integration

The workflows cover:

- backend tests;
- frontend type checking and production build;
- baseline, fault, and replay gate evidence;
- full deterministic fault certification;
- SARIF upload;
- an opt-in live SigNoz job for a configured self-hosted runner.

## Limitations

- The workload and data are synthetic.
- The default model adapter is scripted for repeatability.
- Live SigNoz certification cannot be reproduced in GitHub-hosted CI without a connected deployment and credentials.
- Dashboard and alert schemas depend on the running SigNoz version and must be reviewed before applying them.
- Authentication, billing, Kubernetes deployment, and autonomous remediation are outside this project.

## Security

- Keep `.env`, service-account keys, local databases, and Foundry state out of Git.
- Fault types are allowlisted.
- Structured logs redact configured secret fields.
- Reset operations are limited to the local demo database.
- Run `./scripts/secret-scan.sh` before publishing evidence.

## License

[Apache License 2.0](LICENSE)
