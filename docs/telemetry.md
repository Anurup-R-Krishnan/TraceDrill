# Telemetry specification

## Resource attributes

- `service.name=tracedrill-api`
- `service.version=0.2.0`
- `deployment.environment.name=<environment>`

## Trace hierarchy

```text
POST /api/runs
└── invoke_workflow support_ticket_resolution
    ├── invoke_agent support-agent
    │   ├── chat tracedrill-deterministic-v1
    │   ├── retrieval ticket-knowledge
    │   ├── execute_tool customer_lookup (one span per attempt)
    │   ├── recovery_action cached_customer_lookup
    │   ├── execute_tool refund_policy
    │   └── execute_tool notification
    └── evaluate_contracts
```

## Important attributes

Official GenAI-style attributes are used where applicable:

- `gen_ai.operation.name`
- `gen_ai.provider.name`
- `gen_ai.request.model`
- `gen_ai.response.model`
- `gen_ai.usage.input_tokens`
- `gen_ai.usage.output_tokens`
- `gen_ai.agent.name`
- `gen_ai.agent.version`
- `gen_ai.tool.name`
- `gen_ai.tool.call.id`

TraceDrill-specific fields use the `tracedrill.*` namespace:

- `tracedrill.run.id`
- `tracedrill.scenario.id`
- `tracedrill.policy.version`
- `tracedrill.fault.type`
- `tracedrill.fault.enabled`
- `tracedrill.outcome`
- `tracedrill.contract.violated_count`
- `tracedrill.recovery.type`

## Metrics

| Metric | Type | Unit | Labels |
|---|---|---|---|
| `tracedrill.run.duration` | Histogram | s | scenario, outcome, policy_version |
| `tracedrill.run.count` | Counter | run | scenario, outcome, fault_type |
| `tracedrill.contract.violation.count` | Counter | violation | contract_name, scenario, fault_type |
| `tracedrill.tool.attempt.count` | Counter | attempt | tool_name, result, fault_type |
| `tracedrill.tool.duration` | Histogram | s | tool_name, result |
| `tracedrill.recovery.count` | Counter | recovery | recovery_type, result |
| `tracedrill.evidence.score` | Histogram | 1 | scenario, result_bucket |
| `tracedrill.mcp.investigation.duration` | Histogram | s | result |
| `tracedrill.mcp.query.count` | Counter | query | signal_type, result |

Run IDs, trace IDs, ticket IDs, prompt text, error messages, and tool payloads are deliberately excluded from metric labels.

## Logging

The API writes JSON logs with UTC timestamp, severity, event, message, trace ID, span ID, run ID, scenario, fault type, error type, and redaction state. Authorization values and common secret fields are redacted before console and OTLP export.

Prompt and completion bodies are not captured. The scripted provider emits lengths, fingerprints where useful, and bounded usage data instead.

## Phase 5 hardened recovery spans

Policy v3 emits an explicit recovery span for the control that prevented or contained each fault:

- `recovery_action cached_customer_lookup`
- `recovery_action manual_review_refund`
- `recovery_action pinned_policy_fallback`
- `tracedrill.token_budget_guard` event on the model span
- `recovery_action notification_outbox`

Each recovered operation sets `OperationResult.recovered=true`, increments `tracedrill.recovery.count`, and stores only a low-cardinality recovery type. Run IDs remain span/log attributes and are never metric labels.
