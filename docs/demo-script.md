# Three-minute demo script

## 0:00–0:20 — Hook

“Agent traces tell us what happened, but they do not prove that a proposed fix works. TraceDrill turns an agent incident into a repeatable reliability test.”

## 0:20–0:45 — Product

Show the support refund scenario, six contracts, fixed seed, and timeout fault. Explain that the model is scripted so the failure demonstration remains deterministic and does not depend on internet access.

## 0:45–1:15 — Healthy baseline

Run `Healthy baseline` under policy v1. Show successful completion, all contracts passing, and the root trace in SigNoz.

## 1:15–1:55 — Controlled failure

Run `Tool timeout` under policy v1. Show three timed-out customer-lookup attempts, failed completion, latency/attempt violations, correlated JSON logs, and the triggered SigNoz alert.

## 1:55–2:25 — Investigation

Open the trace. Show the repeated child spans and matching log event. Run the MCP investigation and reveal its trace/log/metric query list. State “probable cause” rather than claiming unsupported certainty.

## 2:25–2:50 — Replay proof

Replay the exact run under hardened policy v3. Show one timed-out attempt, cached fallback, successful completion, lower duration, and zero violations. Open the comparison panel.

## 2:50–3:00 — Close

“TraceDrill shifts observability left. It does not just display a failure; it reproduces it, detects it in SigNoz, and proves the repair against the same scenario.”
