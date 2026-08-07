from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from opentelemetry import metrics


@dataclass(frozen=True)
class Instruments:
    run_duration: object
    run_count: object
    contract_violations: object
    tool_attempts: object
    tool_duration: object
    recovery_count: object
    evidence_score: object
    mcp_duration: object
    mcp_queries: object


@lru_cache(maxsize=1)
def get_instruments() -> Instruments:
    meter = metrics.get_meter("tracedrill", "0.3.0")
    return Instruments(
        run_duration=meter.create_histogram(
            "tracedrill.run.duration", unit="s", description="End-to-end drill duration"
        ),
        run_count=meter.create_counter(
            "tracedrill.run.count", unit="{run}", description="Number of completed drill runs"
        ),
        contract_violations=meter.create_counter(
            "tracedrill.contract.violation.count",
            unit="{violation}",
            description="Reliability contract violations",
        ),
        tool_attempts=meter.create_counter(
            "tracedrill.tool.attempt.count", unit="{attempt}", description="Tool execution attempts"
        ),
        tool_duration=meter.create_histogram(
            "tracedrill.tool.duration", unit="s", description="Tool execution duration"
        ),
        recovery_count=meter.create_counter(
            "tracedrill.recovery.count", unit="{recovery}", description="Recovery actions"
        ),
        evidence_score=meter.create_histogram(
            "tracedrill.evidence.score", unit="1", description="Synthetic retrieval evidence score"
        ),
        mcp_duration=meter.create_histogram(
            "tracedrill.mcp.investigation.duration", unit="s", description="MCP investigation duration"
        ),
        mcp_queries=meter.create_counter(
            "tracedrill.mcp.query.count", unit="{query}", description="MCP evidence queries"
        ),
    )
