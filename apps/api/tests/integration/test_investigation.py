from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from tracedrill.application.investigation_service import InvestigationService
from tracedrill.domain.models import (
    ContractResult,
    FaultConfig,
    OperationResult,
    RunOutcome,
    RunRecord,
    RunStatus,
)
from tracedrill.infrastructure.repositories import RunRepository


TOOLS = [
    {"name": "signoz_get_trace_details", "inputSchema": {"type": "object"}},
    {"name": "signoz_search_logs", "inputSchema": {"type": "object"}},
    {"name": "signoz_query_metrics", "inputSchema": {"type": "object"}},
]


class FakeMCPClient:
    def __init__(self, matching: bool) -> None:
        self.matching = matching

    async def initialize(self) -> dict[str, Any]:
        return {"protocol_version": "2025-11-25"}

    async def list_tools(self) -> list[dict[str, Any]]:
        return TOOLS

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        tool: dict[str, Any] | None = None,
        search_context: str | None = None,
    ) -> dict[str, Any]:
        del tool, search_context
        if not self.matching:
            return {"is_error": False, "content": [{"message": "some other run"}], "raw": {}}
        if name == "signoz_get_trace_details":
            trace_id = arguments["traceId"]
            return {
                "is_error": False,
                "content": [
                    {
                        "traceId": trace_id,
                        "webUrl": f"http://localhost:8080/trace/{trace_id}",
                        "spans": [
                            {
                                "name": "execute_tool customer_lookup",
                                "attributes": {
                                    "tracedrill.run.id": "run_mcp_timeout",
                                    "tracedrill.fault.type": "tool_timeout",
                                    "error.type": "ToolTimeoutError",
                                },
                                "status": "ERROR",
                            }
                        ],
                    }
                ],
                "raw": {},
            }
        if name == "signoz_search_logs":
            return {
                "is_error": False,
                "content": [
                    {
                        "body": "customer_lookup timed out",
                        "run_id": "run_mcp_timeout",
                        "error_type": "ToolTimeoutError",
                    }
                ],
                "raw": {},
            }
        return {
            "is_error": False,
            "content": [{"metricName": "tracedrill.contract.violation.count", "value": 3}],
            "raw": {},
        }


def timeout_run() -> RunRecord:
    now = datetime.now(timezone.utc)
    return RunRecord(
        run_id="run_mcp_timeout",
        scenario_id="support_refund_01",
        seed=42,
        faults=[FaultConfig(type="tool_timeout")],
        policy_version="v1",
        provider_mode="scripted",
        idempotency_key="investigation-test-key",
        status=RunStatus.FAILED,
        outcome=RunOutcome.FAILED,
        created_at=now,
        started_at=now,
        completed_at=now,
        duration_ms=650,
        trace_id="a" * 32,
        operations=[
            OperationResult(
                name="customer_lookup",
                result="failed",
                attempts=3,
                error_type="ToolTimeoutError",
            )
        ],
        contracts=[
            ContractResult(
                name="completion_success",
                passed=False,
                observed="failed",
                threshold="completed",
                explanation="workflow failed",
            )
        ],
    )


@pytest.mark.asyncio
async def test_investigation_requires_real_identifier_and_failure_marker():
    repository = RunRepository()
    run = repository.create(timeout_run())
    service = InvestigationService(repository, client_factory=lambda: FakeMCPClient(matching=True))

    report = await service.investigate(run)

    assert report.status == "completed"
    assert report.probable_root_cause == "customer_lookup failed with ToolTimeoutError"
    assert {"trace", "logs", "metrics"} <= set(report.verified_signals)
    assert any(item.web_url for item in report.evidence if item.signal == "trace")
    assert all(item.verified for item in report.evidence)


@pytest.mark.asyncio
async def test_investigation_does_not_use_local_run_as_root_cause_when_evidence_misses():
    repository = RunRepository()
    run = repository.create(timeout_run())
    service = InvestigationService(repository, client_factory=lambda: FakeMCPClient(matching=False))

    report = await service.investigate(run)

    assert report.status == "insufficient_evidence"
    assert report.probable_root_cause is None
    assert report.verified_signals == ["metrics"]
