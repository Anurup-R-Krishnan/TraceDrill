from __future__ import annotations

import asyncio

from tracedrill.domain.faults import FaultPlan
from tracedrill.domain.models import FaultType


async def send_notification(faults: FaultPlan) -> dict[str, str]:
    await asyncio.sleep(0.012)
    if faults.active(FaultType.DOWNSTREAM_500, "notification"):
        raise RuntimeError("synthetic downstream notification service returned HTTP 500")
    return {"status": "sent", "channel": "synthetic_email", "message_id": "msg_demo_001"}


def queue_notification_fallback() -> dict[str, str]:
    """Persist a deterministic outbox entry when the downstream channel is unavailable."""
    return {
        "status": "queued",
        "channel": "synthetic_outbox",
        "message_id": "msg_demo_outbox_001",
    }
