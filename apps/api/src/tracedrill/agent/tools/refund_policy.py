from __future__ import annotations

import asyncio
from pydantic import BaseModel, ConfigDict

from tracedrill.domain.faults import FaultPlan
from tracedrill.domain.models import FaultType


class RefundDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool
    amount: float
    reason_code: str


async def evaluate_refund_policy(faults: FaultPlan) -> RefundDecision:
    await asyncio.sleep(0.015)
    if faults.active(FaultType.MALFORMED_TOOL_RESULT, "refund_policy"):
        return RefundDecision.model_validate(
            {"approved": "definitely", "refund_amount": "forty-nine", "unexpected": True}
        )
    return RefundDecision(
        approved=True,
        amount=49.99,
        reason_code="DUPLICATE_CHARGE_VERIFIED",
    )


def manual_review_refund_fallback() -> RefundDecision:
    """Fail safely by deferring approval to a human-reviewed queue."""
    return RefundDecision(
        approved=False,
        amount=0.0,
        reason_code="MANUAL_REVIEW_REQUIRED",
    )
