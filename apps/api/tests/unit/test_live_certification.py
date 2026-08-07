from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tracedrill.application.live_certification_service import LiveCertificationService
from tracedrill.domain.live_certification_reporting import write_live_certification_bundle
from tracedrill.domain.models import EvidenceItem, IncidentReport, LiveCertificationRequest, RunRecord


class FakeMCP:
    negotiated_protocol = "2025-11-25"
    server_info = {"name": "signoz-mcp", "version": "test"}

    def __init__(self, *, omit_dashboard: bool = False) -> None:
        self.omit_dashboard = omit_dashboard

    async def initialize(self) -> dict[str, Any]:
        return {"protocol_version": self.negotiated_protocol}

    async def list_tools(self) -> list[dict[str, Any]]:
        names = [
            "signoz_get_trace_details",
            "signoz_search_logs",
            "signoz_query_metrics",
            "signoz_list_metrics",
            "signoz_check_metric_cardinality",
            "signoz_list_dashboards",
            "signoz_list_alert_rules",
        ]
        return [{"name": name, "inputSchema": {"type": "object", "properties": {}}} for name in names]

    async def call_tool(self, name: str, arguments: dict[str, Any], **_: Any) -> dict[str, Any]:
        if name == "signoz_list_metrics":
            return {
                "content": [
                    "tracedrill.run.count tracedrill.run.duration tracedrill.contract.violation.count "
                    "tracedrill.tool.attempt.count tracedrill.tool.duration"
                ],
                "is_error": False,
            }
        if name == "signoz_check_metric_cardinality":
            return {
                "content": [{"labels": ["scenario", "outcome", "fault_type", "policy_version"]}],
                "is_error": False,
            }
        if name == "signoz_list_dashboards":
            names = ["TraceDrill Health", "TraceDrill Agent Engineering", "TraceDrill Incident and Replay"]
            if self.omit_dashboard:
                names.pop()
            return {"content": [{"name": item, "uuid": f"dash-{index}"} for index, item in enumerate(names)], "is_error": False}
        if name == "signoz_list_alert_rules":
            return {
                "content": [
                    {"name": "TraceDrill Contract Violation", "id": "a1"},
                    {"name": "TraceDrill Retry Storm", "id": "a2"},
                    {"name": "TraceDrill Tool Latency", "id": "a3"},
                    {"name": "TraceDrill Failed Run Ratio", "id": "a4"},
                ],
                "is_error": False,
            }
        raise AssertionError(name)


class FakeInvestigation:
    async def investigate(self, run: RunRecord) -> IncidentReport:
        is_fault = run.outcome == "failed"
        trace = EvidenceItem(
            signal="trace",
            query=f"traceId={run.trace_id}",
            result_summary="matching trace",
            verified=True,
            matched_identifiers=[run.run_id, run.trace_id or ""],
        )
        logs = EvidenceItem(
            signal="logs",
            query=f"run={run.run_id}",
            result_summary="matching structured log",
            verified=True,
            matched_identifiers=[run.run_id],
        )
        return IncidentReport(
            run_id=run.run_id,
            status="completed",
            probable_root_cause="injected dependency failure" if is_fault else None,
            summary="grounded",
            evidence=[trace, logs],
            verified_signals=["logs", "trace"],
        )


@pytest.mark.asyncio
async def test_live_certification_passes_with_grounded_signals(tmp_path: Path):
    report = await LiveCertificationService(
        investigation_service=FakeInvestigation(),
        mcp_client=FakeMCP(),
    ).execute(LiveCertificationRequest(ingestion_wait_seconds=0))

    assert report.status == "passed"
    assert report.totals["grounding_rate"] == 1.0
    assert all(case.status == "passed" for case in report.cases)
    assert report.checks["metric_cardinality_safe"] is True

    manifest = write_live_certification_bundle(report, tmp_path / "live")
    assert manifest["status"] == "passed"
    for relative, metadata in manifest["files"].items():
        candidate = tmp_path / "live" / relative
        assert candidate.exists()
        assert candidate.stat().st_size == metadata["bytes"]
    payload = json.loads((tmp_path / "live" / "live-certification.json").read_text())
    assert payload["status"] == "passed"


@pytest.mark.asyncio
async def test_live_certification_fails_when_required_dashboard_is_missing():
    report = await LiveCertificationService(
        investigation_service=FakeInvestigation(),
        mcp_client=FakeMCP(omit_dashboard=True),
    ).execute(LiveCertificationRequest(ingestion_wait_seconds=0))

    assert report.status == "failed"
    assert report.checks["required_dashboards_present"] is False
    assert report.asset_checks["missing_dashboards"] == ["TraceDrill Incident and Replay"]
