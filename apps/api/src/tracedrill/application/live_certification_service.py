from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Protocol

from tracedrill.application.certification_service import CertificationService
from tracedrill.application.investigation_service import InvestigationService
from tracedrill.domain.models import (
    CertificationRequest,
    IncidentReport,
    LiveCertificationCase,
    LiveCertificationReport,
    LiveCertificationRequest,
    LiveSignalCheck,
)
from tracedrill.infrastructure.mcp_client import MCPError, SigNozMCPClient
from tracedrill.settings import get_settings


class MCPClientProtocol(Protocol):
    negotiated_protocol: str | None
    server_info: dict[str, Any]

    async def initialize(self) -> dict[str, Any]: ...
    async def list_tools(self) -> list[dict[str, Any]]: ...
    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        tool: dict[str, Any] | None = None,
        search_context: str | None = None,
    ) -> dict[str, Any]: ...


DEFAULT_METRICS = (
    "tracedrill.run.count",
    "tracedrill.run.duration",
    "tracedrill.contract.violation.count",
    "tracedrill.tool.attempt.count",
    "tracedrill.tool.duration",
)
DEFAULT_DASHBOARDS = (
    "TraceDrill Health",
    "TraceDrill Agent Engineering",
    "TraceDrill Incident and Replay",
)
DEFAULT_ALERTS = (
    "TraceDrill Contract Violation",
    "TraceDrill Retry Storm",
    "TraceDrill Tool Latency",
    "TraceDrill Failed Run Ratio",
)
FORBIDDEN_METRIC_LABEL_FRAGMENTS = (
    "run.id",
    "run_id",
    "trace_id",
    "trace.id",
    "customer",
    "ticket",
    "prompt",
    "error.message",
    "document_id",
)


class LiveCertificationService:
    """Certify that deterministic drills are visible and reproducible in a real SigNoz instance."""

    def __init__(
        self,
        *,
        certification_service: CertificationService | None = None,
        investigation_service: InvestigationService | None = None,
        mcp_client: MCPClientProtocol | None = None,
        manifest_path: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.certification_service = certification_service or CertificationService()
        self.investigation_service = investigation_service or InvestigationService()
        self.mcp_client = mcp_client or SigNozMCPClient(
            settings.mcp_url,
            settings.signoz_api_key,
            timeout_seconds=settings.mcp_timeout_seconds,
        )
        self.manifest_path = manifest_path

    async def execute(self, request: LiveCertificationRequest) -> LiveCertificationReport:
        local = await self.certification_service.execute(
            CertificationRequest(
                seed=request.seed,
                fault_policy=request.fault_policy,
                hardened_policy=request.hardened_policy,
                faults=request.faults,
            )
        )
        from tracedrill.observability.setup import force_flush_observability

        force_flush_observability()
        if request.ingestion_wait_seconds:
            await asyncio.sleep(request.ingestion_wait_seconds)

        initialization = await self.mcp_client.initialize()
        tools = {item.get("name", ""): item for item in await self.mcp_client.list_tools()}
        manifest = self._manifest()

        metric_checks = await self._verify_metrics(tools, manifest["metrics"])
        asset_checks = await self._verify_assets(
            tools,
            manifest["dashboards"],
            manifest["alerts"],
            require_alert_history=request.require_alert_history,
        )

        cases: list[LiveCertificationCase] = []
        for case in local.cases:
            fault_report = await self.investigation_service.investigate(case.fault_run)
            hardened_report = await self.investigation_service.investigate(case.hardened_run)
            signals = self._signal_checks(fault_report, prefix="fault") + self._signal_checks(
                hardened_report, prefix="hardened"
            )
            fault_trace = self._signal_verified(fault_report, "trace")
            fault_logs = self._signal_verified(fault_report, "logs")
            hardened_trace = self._signal_verified(hardened_report, "trace")
            hardened_logs = self._signal_verified(hardened_report, "logs")
            checks = {
                "local_case_passed": case.status == "passed",
                "fault_trace_verified": fault_trace,
                "fault_logs_verified": fault_logs,
                "fault_incident_grounded": fault_report.status == "completed" and fault_trace and fault_logs,
                "hardened_trace_verified": hardened_trace,
                "hardened_logs_verified": hardened_logs,
                "hardened_has_no_root_cause": not hardened_report.probable_root_cause,
            }
            limitations = [*fault_report.limitations, *hardened_report.limitations]
            cases.append(
                LiveCertificationCase(
                    fault=case.fault,
                    status="passed" if all(checks.values()) else "failed",
                    fault_run_id=case.fault_run.run_id,
                    hardened_run_id=case.hardened_run.run_id,
                    fault_trace_id=case.fault_run.trace_id,
                    hardened_trace_id=case.hardened_run.trace_id,
                    checks=checks,
                    signals=signals,
                    limitations=sorted(set(limitations)),
                )
            )

        checks = {
            "local_certification_passed": local.status == "passed",
            "mcp_initialized": bool(initialization.get("protocol_version")),
            "required_evidence_tools_available": not metric_checks["missing_evidence_tools"],
            "required_metrics_present": not metric_checks["missing_metrics"],
            "metric_cardinality_safe": not metric_checks["unsafe_metrics"],
            "required_dashboards_present": not asset_checks["missing_dashboards"],
            "required_alerts_present": not asset_checks["missing_alerts"],
            "alert_history_verified": (
                asset_checks["alert_history_verified"] if request.require_alert_history else True
            ),
            "all_fault_cases_grounded": bool(cases) and all(case.status == "passed" for case in cases),
        }
        passed_cases = sum(case.status == "passed" for case in cases)
        status = "passed" if all(checks.values()) else "failed"
        server_version = str((self.mcp_client.server_info or {}).get("version") or "") or None
        return LiveCertificationReport(
            status=status,
            local_certification_status=local.status,
            protocol_version=self.mcp_client.negotiated_protocol,
            server_version=server_version,
            checks=checks,
            metric_checks=metric_checks,
            asset_checks=asset_checks,
            cases=cases,
            totals={
                "faults_tested": len(cases),
                "faults_grounded": passed_cases,
                "grounding_rate": passed_cases / len(cases) if cases else 0.0,
                "metrics_present": len(metric_checks["found_metrics"]),
                "dashboards_present": len(asset_checks["found_dashboards"]),
                "alerts_present": len(asset_checks["found_alerts"]),
            },
            limitations=(
                []
                if status == "passed"
                else [
                    "This report fails closed when SigNoz evidence, assets, or safe metric cardinality cannot be proven.",
                    "OTLP ingestion and alert evaluation may require a short wait before rerunning certification.",
                ]
            ),
        )

    def _manifest(self) -> dict[str, list[str]]:
        if self.manifest_path and self.manifest_path.exists():
            try:
                import yaml

                payload = yaml.safe_load(self.manifest_path.read_text()) or {}
                return {
                    "metrics": list(payload.get("required_metrics") or DEFAULT_METRICS),
                    "dashboards": list(payload.get("required_dashboards") or DEFAULT_DASHBOARDS),
                    "alerts": list(payload.get("required_alerts") or DEFAULT_ALERTS),
                }
            except (OSError, ValueError, TypeError):
                pass
        return {
            "metrics": list(DEFAULT_METRICS),
            "dashboards": list(DEFAULT_DASHBOARDS),
            "alerts": list(DEFAULT_ALERTS),
        }

    async def _verify_metrics(self, tools: dict[str, dict[str, Any]], required_metrics: list[str]) -> dict[str, Any]:
        evidence_tools = {"signoz_get_trace_details", "signoz_search_logs", "signoz_query_metrics", "signoz_list_metrics", "signoz_check_metric_cardinality"}
        result: dict[str, Any] = {
            "missing_evidence_tools": sorted(evidence_tools - set(tools)),
            "found_metrics": [],
            "missing_metrics": list(required_metrics),
            "cardinality": {},
            "unsafe_metrics": [],
        }
        if "signoz_list_metrics" not in tools:
            result["missing_evidence_tools"].append("signoz_list_metrics")
            result["missing_evidence_tools"] = sorted(set(result["missing_evidence_tools"]))
            return result

        response = await self.mcp_client.call_tool(
            "signoz_list_metrics",
            {"searchText": "tracedrill", "limit": 200},
            tool=tools["signoz_list_metrics"],
            search_context="Verify TraceDrill metrics for live hackathon certification.",
        )
        blob = json.dumps(response, default=str).lower()
        found = [metric for metric in required_metrics if metric.lower() in blob]
        result["found_metrics"] = found
        result["missing_metrics"] = sorted(set(required_metrics) - set(found))

        if "signoz_check_metric_cardinality" not in tools:
            result["cardinality_status"] = "tool_unavailable"
            return result

        for metric in found:
            cardinality = await self.mcp_client.call_tool(
                "signoz_check_metric_cardinality",
                {"metricName": metric},
                tool=tools["signoz_check_metric_cardinality"],
                search_context=f"Audit label cardinality for {metric} before TraceDrill submission.",
            )
            labels = self._label_names(cardinality)
            unsafe = sorted(
                fragment
                for fragment in FORBIDDEN_METRIC_LABEL_FRAGMENTS
                if any(fragment == label or fragment in label for label in labels)
            )
            result["cardinality"][metric] = {
                "safe": not unsafe and not cardinality.get("is_error", False),
                "forbidden_fragments": unsafe,
                "response": cardinality,
            }
            if unsafe or cardinality.get("is_error", False):
                result["unsafe_metrics"].append(metric)
        return result

    async def _verify_assets(
        self,
        tools: dict[str, dict[str, Any]],
        required_dashboards: list[str],
        required_alerts: list[str],
        *,
        require_alert_history: bool,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "found_dashboards": [],
            "missing_dashboards": list(required_dashboards),
            "found_alerts": [],
            "missing_alerts": list(required_alerts),
            "alert_history_verified": not require_alert_history,
            "alert_history": {},
        }
        if "signoz_list_dashboards" in tools:
            response = await self.mcp_client.call_tool(
                "signoz_list_dashboards",
                {"limit": 200, "offset": 0},
                tool=tools["signoz_list_dashboards"],
                search_context="Verify TraceDrill dashboards exist before final release.",
            )
            blob = json.dumps(response, default=str)
            result["found_dashboards"] = [name for name in required_dashboards if name in blob]
            result["missing_dashboards"] = sorted(set(required_dashboards) - set(result["found_dashboards"]))

        alert_response: dict[str, Any] | None = None
        if "signoz_list_alert_rules" in tools:
            alert_response = await self.mcp_client.call_tool(
                "signoz_list_alert_rules",
                {"limit": 200, "offset": 0},
                tool=tools["signoz_list_alert_rules"],
                search_context="Verify TraceDrill alert rules exist before final release.",
            )
            blob = json.dumps(alert_response, default=str)
            result["found_alerts"] = [name for name in required_alerts if name in blob]
            result["missing_alerts"] = sorted(set(required_alerts) - set(result["found_alerts"]))

        if require_alert_history and alert_response and "signoz_get_alert_history" in tools:
            rule_ids = self._named_ids(alert_response)
            verified = False
            for name in required_alerts:
                rule_id = rule_ids.get(name)
                if not rule_id:
                    result["alert_history"][name] = {"status": "missing_rule_id"}
                    continue
                history = await self.mcp_client.call_tool(
                    "signoz_get_alert_history",
                    {"ruleId": rule_id},
                    tool=tools["signoz_get_alert_history"],
                    search_context=f"Verify that {name} evaluated during the TraceDrill live drill.",
                )
                history_blob = json.dumps(history, default=str).lower()
                has_state = any(token in history_blob for token in ("firing", "resolved", "inactive", "ok"))
                result["alert_history"][name] = {
                    "status": "verified" if has_state and not history.get("is_error", False) else "unverified",
                    "response": history,
                }
                verified = verified or has_state
            result["alert_history_verified"] = verified
        elif require_alert_history:
            result["alert_history_verified"] = False
        return result


    @staticmethod
    def _label_names(value: Any) -> set[str]:
        labels: set[str] = set()

        def walk(item: Any, parent_key: str = "") -> None:
            if isinstance(item, dict):
                for key, child in item.items():
                    normalized_key = key.lower().replace("-", "_")
                    if isinstance(child, str) and normalized_key in {
                        "key", "name", "label", "attribute_key", "attributekey"
                    }:
                        labels.add(child.lower())
                    elif isinstance(child, list) and normalized_key in {"labels", "attributes", "keys"}:
                        for entry in child:
                            if isinstance(entry, str):
                                labels.add(entry.lower())
                            else:
                                walk(entry, normalized_key)
                    else:
                        walk(child, normalized_key)
            elif isinstance(item, list):
                for child in item:
                    walk(child, parent_key)

        walk(value)
        return labels

    @staticmethod
    def _named_ids(response: dict[str, Any]) -> dict[str, str]:
        found: dict[str, str] = {}

        def walk(value: Any) -> None:
            if isinstance(value, dict):
                name = next(
                    (value.get(key) for key in ("name", "alert", "alertName", "title") if isinstance(value.get(key), str)),
                    None,
                )
                identifier = next(
                    (value.get(key) for key in ("id", "uuid", "ruleId") if isinstance(value.get(key), str)),
                    None,
                )
                if name and identifier:
                    found[name] = identifier
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(response)
        return found

    @staticmethod
    def _signal_verified(report: IncidentReport, signal: str) -> bool:
        return any(item.signal == signal and item.verified for item in report.evidence)

    @staticmethod
    def _signal_checks(report: IncidentReport, *, prefix: str) -> list[LiveSignalCheck]:
        return [
            LiveSignalCheck(
                signal=f"{prefix}:{item.signal}",
                passed=item.verified,
                summary=item.result_summary,
                matched_identifiers=item.matched_identifiers,
                query=item.query,
                web_url=item.web_url,
            )
            for item in report.evidence
        ]
