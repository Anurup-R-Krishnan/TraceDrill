from __future__ import annotations

import asyncio
from dataclasses import dataclass

from tracedrill.domain.faults import FaultPlan
from tracedrill.domain.models import FaultType
from tracedrill.observability.spans import operation_span


@dataclass(frozen=True)
class RetrievalResult:
    policy_reference: str
    evidence_score: float
    result_bucket: str


async def retrieve_ticket_knowledge(faults: FaultPlan) -> RetrievalResult:
    with operation_span(
        "retrieval ticket-knowledge",
        attributes={
            "gen_ai.operation.name": "retrieval",
            "tracedrill.retrieval.datasource": "synthetic_policy_kb",
        },
    ) as span:
        await asyncio.sleep(0.008)
        corrupted = faults.active(FaultType.RETRIEVAL_CORRUPTION, "ticket_knowledge")
        score = 0.24 if corrupted else 0.92
        bucket = "low" if score < 0.70 else "high"
        span.set_attribute("tracedrill.retrieval.result_count", 1)
        span.set_attribute("tracedrill.evidence.score", score)
        span.set_attribute("tracedrill.retrieval.result_bucket", bucket)
        if corrupted:
            span.add_event("tracedrill.retrieval_corruption", {"fault.injected": True})
        return RetrievalResult(
            policy_reference="KB-DEMO-IRRELEVANT" if corrupted else "KB-REFUND-DUPLICATE-CHARGE",
            evidence_score=score,
            result_bucket=bucket,
        )


def trusted_policy_fallback() -> RetrievalResult:
    """Return a pinned, locally reviewed policy reference for safe recovery drills."""
    return RetrievalResult(
        policy_reference="KB-REFUND-DUPLICATE-CHARGE-PINNED",
        evidence_score=0.95,
        result_bucket="high",
    )
