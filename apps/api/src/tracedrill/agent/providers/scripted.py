from __future__ import annotations

import asyncio
from dataclasses import dataclass

from opentelemetry.trace import SpanKind

from tracedrill.domain.faults import FaultPlan
from tracedrill.domain.models import FaultType
from tracedrill.observability.spans import operation_span


@dataclass(frozen=True)
class ModelResult:
    intent: str
    action: str
    input_tokens: int
    output_tokens: int
    summary: str
    budget_guard_triggered: bool = False


class ScriptedProvider:
    name = "scripted"
    model = "tracedrill-deterministic-v1"

    async def decide(
        self,
        ticket_message: str,
        faults: FaultPlan,
        *,
        token_budget_limit: int | None = None,
    ) -> ModelResult:
        with operation_span(
            f"chat {self.model}",
            kind=SpanKind.CLIENT,
            attributes={
                "gen_ai.operation.name": "chat",
                "gen_ai.provider.name": self.name,
                "gen_ai.request.model": self.model,
                "tracedrill.content.capture": False,
                "tracedrill.input.length": len(ticket_message),
            },
        ) as span:
            await asyncio.sleep(0.005)
            budget_fault = faults.active(FaultType.TOKEN_BUDGET_BREACH, "scripted_model")
            guard_triggered = bool(budget_fault and token_budget_limit is not None)
            if budget_fault and not guard_triggered:
                input_tokens, output_tokens = 1_750, 600
            elif guard_triggered:
                # Deterministic compact request selected before the oversized call is sent.
                input_tokens, output_tokens = 640, 220
                span.add_event(
                    "tracedrill.token_budget_guard",
                    {"budget.limit": token_budget_limit or 0, "fault.injected": True},
                )
            else:
                input_tokens, output_tokens = 180, 72
            span.set_attribute("gen_ai.response.model", self.model)
            span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
            return ModelResult(
                intent="duplicate_charge_refund",
                action="verify_customer_then_refund",
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                summary="Verify the synthetic customer, validate refund policy, then notify the customer.",
                budget_guard_triggered=guard_triggered,
            )
