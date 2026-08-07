from __future__ import annotations

import asyncio
from dataclasses import dataclass

from tracedrill.domain.faults import FaultPlan
from tracedrill.domain.models import FaultType


@dataclass(frozen=True)
class CustomerRecord:
    customer_id: str
    account_status: str
    duplicate_charge_verified: bool
    source: str = "live_demo_tool"


async def customer_lookup(faults: FaultPlan, attempt: int) -> CustomerRecord:
    if faults.active(FaultType.TOOL_TIMEOUT, "customer_lookup"):
        delay_ms = int(faults.parameter(FaultType.TOOL_TIMEOUT, "delay_ms", 600))
        await asyncio.sleep(delay_ms / 1000)
    elif faults.active(FaultType.RETRY_STORM, "customer_lookup"):
        fail_attempts = int(faults.parameter(FaultType.RETRY_STORM, "fail_attempts", 5))
        await asyncio.sleep(0.02)
        if attempt <= fail_attempts:
            raise ConnectionError("synthetic customer service connection failure")
    else:
        await asyncio.sleep(0.018)

    return CustomerRecord(
        customer_id="cust_demo_001",
        account_status="active",
        duplicate_charge_verified=True,
    )


def cached_customer_lookup() -> CustomerRecord:
    return CustomerRecord(
        customer_id="cust_demo_001",
        account_status="active",
        duplicate_charge_verified=True,
        source="cached_fallback",
    )
