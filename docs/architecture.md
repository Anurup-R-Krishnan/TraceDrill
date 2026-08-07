# Architecture

TraceDrill is intentionally a modular monolith. The product needs meaningful telemetry boundaries, not artificial microservices.

```mermaid
flowchart LR
    UI[React web app] --> API[FastAPI API]
    API --> RUN[Scenario runner]
    RUN --> AGENT[Deterministic support agent]
    AGENT --> MODEL[Scripted model adapter]
    AGENT --> RET[Retrieval]
    AGENT --> CUSTOMER[Customer lookup]
    AGENT --> POLICY[Refund policy]
    AGENT --> NOTIFY[Notification]
    RUN --> CONTRACTS[Contract evaluator]
    RUN --> DB[(SQLite)]
    API --> MCP[SigNoz MCP]
    API -. OTLP HTTP .-> COL[SigNoz OTel Collector]
    COL --> SIGNOZ[(SigNoz)]
    MCP --> SIGNOZ
```

## Core flow

```mermaid
sequenceDiagram
    actor User
    participant UI
    participant API
    participant Agent
    participant Tool
    participant SigNoz
    participant MCP

    User->>UI: Run tool_timeout with policy v1
    UI->>API: POST /api/runs
    API->>Agent: execute fixed scenario and seed
    Agent->>Tool: customer_lookup attempt 1
    Tool-->>Agent: deterministic timeout
    Agent->>Tool: attempts 2 and 3
    Tool-->>Agent: deterministic timeout
    Agent-->>API: failed outcome + observations
    API->>API: evaluate six contracts
    Note over API,SigNoz: OTLP traces, metrics and logs
    SigNoz-->>User: dashboard and alert evidence
    User->>API: replay with hardened policy v3
    API->>Agent: same scenario, seed and fault
    Agent->>Tool: one timed-out attempt
    Agent->>Agent: cached fallback
    Agent-->>API: completed outcome
    User->>MCP: investigate actual SigNoz telemetry
```

## Persistence boundary

SQLite stores scenarios, run summaries, operation observations, contract results, and MCP reports. It does not duplicate raw telemetry. SigNoz remains the telemetry system of record.
