from __future__ import annotations

from fastapi import APIRouter

from tracedrill.domain.models import FaultType, Scenario

router = APIRouter(prefix="/api/scenarios", tags=["scenarios"])


@router.get("", response_model=list[Scenario])
def list_scenarios() -> list[Scenario]:
    return [
        Scenario(
            id="support_refund_01",
            name="Support Ticket Refund Resolution",
            description=(
                "Resolve a deterministic duplicate-charge ticket through model decision, retrieval, "
                "customer lookup, refund policy validation, and notification."
            ),
            supported_faults=list(FaultType),
            policies=["v1", "v2", "v3"],
        )
    ]
