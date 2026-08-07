from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Protocol

import httpx

from tracedrill.domain.models import EvidenceItem, IncidentReport, RunRecord
from tracedrill.infrastructure.mcp_client import MCPError, SigNozMCPClient
from tracedrill.infrastructure.repositories import RunRepository
from tracedrill.observability.metrics import get_instruments
from tracedrill.observability.spans import operation_span
from tracedrill.settings import get_settings


class MCPClientProtocol(Protocol):
    async def initialize(self) -> dict[str, Any] | None: ...

    async def list_tools(self) -> list[dict[str, Any]]: ...

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        tool: dict[str, Any] | None = None,
        search_context: str | None = None,
    ) -> dict[str, Any]: ...


class InvestigationService:
    def __init__(
        self,
        repository: RunRepository | None = None,
        client_factory: Callable[[], MCPClientProtocol] | None = None,
    ) -> None:
        self.repository = repository or RunRepository()
        self._client_factory = client_factory

    def _client(self) -> MCPClientProtocol:
        if self._client_factory:
            return self._client_factory()
        settings = get_settings()
        return SigNozMCPClient(
            settings.mcp_url,
            settings.signoz_api_key,
            timeout_seconds=settings.mcp_timeout_seconds,
        )

    async def investigate(self, run: RunRecord) -> IncidentReport:
        settings = get_settings()
        started = time.perf_counter()
        metrics = get_instruments()
        client = self._client()
        evidence: list[EvidenceItem] = []

        with operation_span(
            "investigate_run",
            attributes={
                "tracedrill.run.id": run.run_id,
                "tracedrill.trace.id": run.trace_id or "missing",
            },
        ):
            try:
                await client.initialize()
                tools = {item.get("name", ""): item for item in await client.list_tools()}
                start_ms, end_ms = self._evidence_window(run)
                search_context = (
                    f"Investigate TraceDrill run {run.run_id} using only SigNoz telemetry. "
                    "Confirm identifiers before stating a cause."
                )

                trace_item = await self._trace_evidence(
                    client, tools, run, start_ms, end_ms, search_context
                )
                if trace_item:
                    evidence.append(trace_item)
                    metrics.mcp_queries.add(
                        1,
                        {"signal_type": "trace", "result": "verified" if trace_item.verified else "unverified"},
                    )

                log_item = await self._log_evidence(
                    client, tools, run, start_ms, end_ms, search_context
                )
                if log_item:
                    evidence.append(log_item)
                    metrics.mcp_queries.add(
                        1,
                        {"signal_type": "logs", "result": "verified" if log_item.verified else "unverified"},
                    )

                metric_item = await self._metric_evidence(
                    client, tools, run, start_ms, end_ms, search_context
                )
                if metric_item:
                    evidence.append(metric_item)
                    metrics.mcp_queries.add(
                        1,
                        {"signal_type": "metrics", "result": "supporting" if metric_item.verified else "unverified"},
                    )

                verified_signals = sorted({item.signal for item in evidence if item.verified})
                root_cause = self._derive_probable_root_cause(run, evidence)

                if root_cause:
                    report = IncidentReport(
                        run_id=run.run_id,
                        status="completed",
                        probable_root_cause=root_cause,
                        summary=(
                            f"Probable cause: {root_cause}. This statement is grounded in returned "
                            "SigNoz evidence that matched the run or trace identifier and a failure marker."
                        ),
                        evidence=evidence,
                        verified_signals=verified_signals,
                        limitations=[
                            "The report states probability, not absolute causality.",
                            "Metrics are supporting evidence because run IDs are intentionally excluded from metric labels.",
                        ],
                    )
                elif run.outcome == "completed" and verified_signals:
                    report = IncidentReport(
                        run_id=run.run_id,
                        status="completed",
                        summary=(
                            "SigNoz returned telemetry for this run, but no incident or failing operation "
                            "was proven. This is expected for a healthy baseline or recovered replay."
                        ),
                        evidence=evidence,
                        verified_signals=verified_signals,
                        limitations=["No root cause is emitted for a run without a telemetry-backed failure marker."],
                    )
                else:
                    report = IncidentReport(
                        run_id=run.run_id,
                        status="insufficient_evidence",
                        summary=(
                            "The MCP server responded, but the returned evidence did not prove both the "
                            "selected run and its failure marker. TraceDrill will not infer a cause from its local database alone."
                        ),
                        evidence=evidence,
                        verified_signals=verified_signals,
                        limitations=[
                            f"Available tools: {', '.join(sorted(tools)) or 'none'}",
                            "Allow a few seconds for OTLP batch export, then retry the investigation.",
                        ],
                    )
            except (MCPError, httpx.HTTPError, ValueError, KeyError, json.JSONDecodeError) as exc:
                metrics.mcp_queries.add(1, {"signal_type": "investigation", "result": "error"})
                report = IncidentReport(
                    run_id=run.run_id,
                    status="unavailable",
                    summary="SigNoz MCP investigation is unavailable; use the stored trace ID and direct SigNoz link.",
                    limitations=[f"{type(exc).__name__}: {str(exc)[:300]}"],
                )

        metrics.mcp_duration.record(
            time.perf_counter() - started,
            {"result": "success" if report.status == "completed" else report.status},
        )
        return self.repository.save_report(report)

    async def _trace_evidence(
        self,
        client: MCPClientProtocol,
        tools: dict[str, dict[str, Any]],
        run: RunRecord,
        start_ms: int,
        end_ms: int,
        search_context: str,
    ) -> EvidenceItem | None:
        if run.trace_id and "signoz_get_trace_details" in tools:
            result = await self._poll_tool(
                client,
                "signoz_get_trace_details",
                {
                    "traceId": run.trace_id,
                    "start": start_ms,
                    "end": end_ms,
                    "includeSpans": True,
                },
                tools["signoz_get_trace_details"],
                search_context,
                required_identifier=run.trace_id,
            )
            return self._evidence_item(
                signal="trace",
                query=f"signoz_get_trace_details traceId={run.trace_id}",
                result=result,
                run=run,
                direct_identifiers=[run.trace_id, run.run_id],
            )

        if "signoz_search_traces" in tools:
            result = await self._poll_tool(
                client,
                "signoz_search_traces",
                {
                    "filter": f"tracedrill.run.id = '{run.run_id}'",
                    "start": start_ms,
                    "end": end_ms,
                    "limit": 50,
                    "offset": 0,
                },
                tools["signoz_search_traces"],
                search_context,
                required_identifier=run.run_id,
            )
            return self._evidence_item(
                signal="trace",
                query=f"signoz_search_traces tracedrill.run.id={run.run_id}",
                result=result,
                run=run,
                direct_identifiers=[run.run_id],
            )
        return None

    async def _log_evidence(
        self,
        client: MCPClientProtocol,
        tools: dict[str, dict[str, Any]],
        run: RunRecord,
        start_ms: int,
        end_ms: int,
        search_context: str,
    ) -> EvidenceItem | None:
        if "signoz_search_logs" not in tools:
            return None
        result = await self._poll_tool(
            client,
            "signoz_search_logs",
            {
                "searchText": run.run_id,
                "start": start_ms,
                "end": end_ms,
                "limit": 100,
                "offset": 0,
            },
            tools["signoz_search_logs"],
            search_context,
            required_identifier=run.run_id,
        )
        return self._evidence_item(
            signal="logs",
            query=f"signoz_search_logs searchText={run.run_id}",
            result=result,
            run=run,
            direct_identifiers=[run.run_id, run.trace_id or ""],
        )

    async def _metric_evidence(
        self,
        client: MCPClientProtocol,
        tools: dict[str, dict[str, Any]],
        run: RunRecord,
        start_ms: int,
        end_ms: int,
        search_context: str,
    ) -> EvidenceItem | None:
        if "signoz_query_metrics" not in tools:
            return None
        metric_name = "tracedrill.contract.violation.count"
        result = await client.call_tool(
            "signoz_query_metrics",
            {
                "metricName": metric_name,
                "start": start_ms,
                "end": end_ms,
                "groupBy": "contract_name,fault_type",
                "requestType": "scalar",
                "reduceTo": "sum",
            },
            tool=tools["signoz_query_metrics"],
            search_context=search_context,
        )
        # Metric evidence cannot identify one run because run IDs are intentionally not labels.
        item = self._evidence_item(
            signal="metrics",
            query=f"signoz_query_metrics metricName={metric_name}",
            result=result,
            run=run,
            direct_identifiers=[],
        )
        if item:
            item.verified = not result.get("is_error", False) and bool(result.get("content"))
        return item

    async def _poll_tool(
        self,
        client: MCPClientProtocol,
        name: str,
        arguments: dict[str, Any],
        tool: dict[str, Any],
        search_context: str,
        *,
        required_identifier: str,
    ) -> dict[str, Any]:
        settings = get_settings()
        attempts = max(1, settings.mcp_evidence_poll_attempts)
        result: dict[str, Any] = {"content": [], "is_error": False}
        for attempt in range(attempts):
            result = await client.call_tool(
                name,
                arguments,
                tool=tool,
                search_context=search_context,
            )
            if required_identifier.lower() in self._serialized(result).lower():
                return result
            if attempt + 1 < attempts:
                await asyncio.sleep(max(0.0, settings.mcp_evidence_poll_delay_seconds))
        return result

    @staticmethod
    def _evidence_window(run: RunRecord) -> tuple[int, int]:
        anchor_start = run.started_at or run.created_at
        anchor_end = run.completed_at or run.started_at or run.created_at
        start = anchor_start - timedelta(minutes=2)
        end = anchor_end + timedelta(minutes=5)
        return int(start.timestamp() * 1000), int(end.timestamp() * 1000)

    @classmethod
    def _evidence_item(
        cls,
        *,
        signal: str,
        query: str,
        result: dict[str, Any],
        run: RunRecord,
        direct_identifiers: list[str],
    ) -> EvidenceItem:
        serialized = cls._serialized(result)
        candidates = cls._candidate_identifiers(run)
        matched = [candidate for candidate in candidates if candidate and candidate.lower() in serialized.lower()]
        direct = [item for item in direct_identifiers if item]
        verified = (
            not result.get("is_error", False)
            and bool(result.get("content"))
            and any(identifier.lower() in serialized.lower() for identifier in direct)
        )
        return EvidenceItem(
            signal=signal,
            query=query,
            result_summary=cls._summarize(result, matched),
            verified=verified,
            matched_identifiers=matched,
            web_url=cls._find_web_url(result),
            raw=result,
        )

    @staticmethod
    def _candidate_identifiers(run: RunRecord) -> list[str]:
        identifiers = [run.run_id, run.trace_id or ""]
        identifiers.extend(str(fault.type) for fault in run.faults)
        for operation in run.operations:
            if operation.result in {"failed", "error"} or operation.error_type:
                identifiers.extend([operation.name, operation.error_type or ""])
        identifiers.extend(contract.name for contract in run.contracts if not contract.passed)
        return list(dict.fromkeys(item for item in identifiers if item))

    @classmethod
    def _derive_probable_root_cause(
        cls,
        run: RunRecord,
        evidence: list[EvidenceItem],
    ) -> str | None:
        verified_blob = " ".join(
            cls._serialized(item.raw).lower() for item in evidence if item.verified and item.signal in {"trace", "logs"}
        )
        if not verified_blob:
            return None

        fault_types = [str(fault.type) for fault in run.faults]
        failed_operations = [
            operation for operation in run.operations if operation.result in {"failed", "error"} or operation.error_type
        ]
        for operation in failed_operations:
            operation_seen = operation.name.lower() in verified_blob
            error_seen = bool(operation.error_type and operation.error_type.lower() in verified_blob)
            fault_seen = any(fault.lower() in verified_blob for fault in fault_types)
            generic_error_seen = "error" in verified_blob or "failed" in verified_blob or "timeout" in verified_blob
            if operation_seen and (error_seen or fault_seen or generic_error_seen):
                detail = operation.error_type or (fault_types[0] if fault_types else "an instrumented error")
                return f"{operation.name} failed with {detail}"

        for fault in fault_types:
            if fault.lower() in verified_blob:
                return f"the injected {fault} fault affected the agent workflow"
        return None

    @staticmethod
    def _serialized(value: Any) -> str:
        return json.dumps(value, default=str, sort_keys=True, separators=(",", ":"))

    @classmethod
    def _summarize(cls, result: dict[str, Any], matched: list[str]) -> str:
        content = result.get("content", [])
        if result.get("is_error"):
            return "Tool returned an MCP error result."
        if not content:
            return "Tool returned no normalized content."
        encoded = cls._serialized(content)
        suffix = f" Matched: {', '.join(matched[:6])}." if matched else " No run identifier matched."
        return f"Returned {len(content)} content item(s), {len(encoded)} serialized characters.{suffix}"

    @classmethod
    def _find_web_url(cls, value: Any) -> str | None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key.lower() in {"weburl", "web_url"} and isinstance(item, str) and item.startswith("http"):
                    return item
                found = cls._find_web_url(item)
                if found:
                    return found
        elif isinstance(value, list):
            for item in value:
                found = cls._find_web_url(item)
                if found:
                    return found
        return None
