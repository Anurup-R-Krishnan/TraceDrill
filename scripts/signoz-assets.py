#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
API_SRC = ROOT / "apps" / "api" / "src"
sys.path.insert(0, str(API_SRC))

from tracedrill.infrastructure.mcp_client import MCPError, SigNozMCPClient  # noqa: E402
from tracedrill.settings import get_settings  # noqa: E402

MANIFEST_PATH = ROOT / "configs" / "signoz" / "assets-manifest.yaml"


def load_manifest() -> dict[str, Any]:
    return yaml.safe_load(MANIFEST_PATH.read_text())


def make_client() -> SigNozMCPClient:
    settings = get_settings()
    return SigNozMCPClient(
        settings.mcp_url,
        settings.signoz_api_key,
        timeout_seconds=settings.mcp_timeout_seconds,
    )


def serialized(value: Any) -> str:
    return json.dumps(value, default=str, sort_keys=True)


def recursive_names(value: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() in {"name", "title", "alert", "alertname", "metricname", "metric_name"}:
                if isinstance(item, str):
                    names.add(item)
            names.update(recursive_names(item))
    elif isinstance(value, list):
        for item in value:
            names.update(recursive_names(item))
    return names


def named_identifiers(value: Any) -> dict[str, str]:
    found: dict[str, str] = {}
    if isinstance(value, dict):
        name = next(
            (
                value.get(key)
                for key in ("name", "title", "alert", "alertName")
                if isinstance(value.get(key), str)
            ),
            None,
        )
        identifier = next(
            (
                value.get(key)
                for key in ("uuid", "id", "ruleId")
                if isinstance(value.get(key), str)
            ),
            None,
        )
        if name and identifier:
            found[name] = identifier
        for item in value.values():
            found.update(named_identifiers(item))
    elif isinstance(value, list):
        for item in value:
            found.update(named_identifiers(item))
    return found


def find_payload(value: Any, required_keys: set[str]) -> dict[str, Any] | None:
    if isinstance(value, dict):
        if required_keys <= set(value):
            return value
        for item in value.values():
            found = find_payload(item, required_keys)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = find_payload(item, required_keys)
            if found:
                return found
    return None


def safe_filename(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", value).strip("-").lower()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def initialized() -> tuple[SigNozMCPClient, dict[str, dict[str, Any]], list[dict[str, Any]]]:
    client = make_client()
    await client.initialize()
    tools = {item.get("name", ""): item for item in await client.list_tools()}
    resources = await client.list_resources() if "resources" in client.server_capabilities else []
    return client, tools, resources


async def inspect_command(output: Path | None) -> int:
    client, tools, resources = await initialized()
    payload = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "protocol_version": client.negotiated_protocol,
        "server_info": client.server_info,
        "server_capabilities": client.server_capabilities,
        "tools": {
            name: {
                "description": tool.get("description"),
                "inputSchema": tool.get("inputSchema") or {},
            }
            for name, tool in sorted(tools.items())
        },
        "resources": sorted(item.get("uri", "") for item in resources if item.get("uri")),
    }
    encoded = json.dumps(payload, indent=2)
    print(encoded)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(encoded + "\n")
    return 0


async def snapshot_command() -> int:
    manifest = load_manifest()
    client, _, resources = await initialized()
    available = {item.get("uri", "") for item in resources}
    destination = ROOT / "configs" / "signoz" / "resources"
    destination.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    missing: list[str] = []
    written: list[str] = []

    for uri in manifest["schema_resources"]:
        if uri not in available:
            missing.append(uri)
            continue
        contents = await client.read_resource(uri)
        text_parts: list[str] = []
        for item in contents:
            text = item.get("text")
            if isinstance(text, str):
                text_parts.append(text)
            elif item.get("blob"):
                text_parts.append(str(item["blob"]))
        header = f"<!-- Source: {uri} -->\n<!-- Captured: {datetime.now(timezone.utc).isoformat()} -->\n\n"
        path = destination / f"{stamp}_{safe_filename(uri)}.md"
        path.write_text(header + "\n\n".join(text_parts) + "\n")
        written.append(str(path.relative_to(ROOT)))

    print(json.dumps({"written": written, "missing": missing}, indent=2))
    return 0 if written else 2


async def verification_payload() -> dict[str, Any]:
    manifest = load_manifest()
    client, tools, _ = await initialized()
    available_tools = set(tools)
    required_tools = set(manifest["required_tools"]["evidence"] + manifest["required_tools"]["assets"])

    results: dict[str, Any] = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "protocol_version": client.negotiated_protocol,
        "server_info": client.server_info,
        "missing_tools": sorted(required_tools - available_tools),
        "metrics": {"found": [], "missing": list(manifest["required_metrics"]), "cardinality": {}},
        "dashboards": {"found": [], "missing": list(manifest["required_dashboards"])},
        "alerts": {"found": [], "missing": list(manifest["required_alerts"]), "history": {}},
    }

    if "signoz_list_metrics" in tools:
        response = await client.call_tool(
            "signoz_list_metrics",
            {"searchText": "tracedrill", "limit": 200},
            tool=tools["signoz_list_metrics"],
            search_context="Verify TraceDrill metrics before recording the hackathon demo.",
        )
        blob = serialized(response).lower()
        found = [name for name in manifest["required_metrics"] if name.lower() in blob]
        results["metrics"]["found"] = found
        results["metrics"]["missing"] = sorted(set(manifest["required_metrics"]) - set(found))
        if "signoz_check_metric_cardinality" in tools:
            for metric_name in found:
                cardinality = await client.call_tool(
                    "signoz_check_metric_cardinality",
                    {"metricName": metric_name},
                    tool=tools["signoz_check_metric_cardinality"],
                    search_context=f"Verify {metric_name} does not use unsafe high-cardinality labels.",
                )
                results["metrics"]["cardinality"][metric_name] = cardinality

    dashboard_response: dict[str, Any] | None = None
    if "signoz_list_dashboards" in tools:
        dashboard_response = await client.call_tool(
            "signoz_list_dashboards",
            {"limit": 200, "offset": 0},
            tool=tools["signoz_list_dashboards"],
            search_context="Verify TraceDrill dashboards exist in this SigNoz instance.",
        )
        names = recursive_names(dashboard_response)
        found = [name for name in manifest["required_dashboards"] if name in names]
        results["dashboards"]["found"] = found
        results["dashboards"]["missing"] = sorted(set(manifest["required_dashboards"]) - set(found))

    alert_response: dict[str, Any] | None = None
    if "signoz_list_alert_rules" in tools:
        alert_response = await client.call_tool(
            "signoz_list_alert_rules",
            {"limit": 200, "offset": 0},
            tool=tools["signoz_list_alert_rules"],
            search_context="Verify TraceDrill alert rules exist in this SigNoz instance.",
        )
        names = recursive_names(alert_response)
        found = [name for name in manifest["required_alerts"] if name in names]
        results["alerts"]["found"] = found
        results["alerts"]["missing"] = sorted(set(manifest["required_alerts"]) - set(found))
        if "signoz_get_alert_history" in tools:
            identifiers = named_identifiers(alert_response)
            for name in found:
                rule_id = identifiers.get(name)
                if not rule_id:
                    results["alerts"]["history"][name] = {"status": "missing_rule_id"}
                    continue
                history = await client.call_tool(
                    "signoz_get_alert_history",
                    {"ruleId": rule_id},
                    tool=tools["signoz_get_alert_history"],
                    search_context=f"Inspect evaluation history for {name}.",
                )
                results["alerts"]["history"][name] = history

    failures = (
        len(results["missing_tools"])
        + len(results["metrics"]["missing"])
        + len(results["dashboards"]["missing"])
        + len(results["alerts"]["missing"])
    )
    results["status"] = "ready" if failures == 0 else "incomplete"
    return results


async def verify_command(output: Path | None) -> int:
    results = await verification_payload()
    encoded = json.dumps(results, indent=2)
    print(encoded)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(encoded + "\n")
    return 0 if results["status"] == "ready" else 2


async def export_command() -> int:
    manifest = load_manifest()
    client, tools, _ = await initialized()
    required = {"signoz_list_dashboards", "signoz_get_dashboard", "signoz_list_alert_rules", "signoz_get_alert"}
    missing = sorted(required - set(tools))
    if missing:
        raise MCPError(f"Asset export tools unavailable: {', '.join(missing)}")

    dashboard_listing = await client.call_tool(
        "signoz_list_dashboards",
        {"limit": 200, "offset": 0},
        tool=tools["signoz_list_dashboards"],
        search_context="Locate TraceDrill dashboards for reproducible export.",
    )
    alert_listing = await client.call_tool(
        "signoz_list_alert_rules",
        {"limit": 200, "offset": 0},
        tool=tools["signoz_list_alert_rules"],
        search_context="Locate TraceDrill alert rules for reproducible export.",
    )
    dashboard_ids = named_identifiers(dashboard_listing)
    alert_ids = named_identifiers(alert_listing)
    written: list[dict[str, Any]] = []
    unresolved: list[dict[str, str]] = []

    dashboard_dir = ROOT / "configs" / "dashboards"
    alert_dir = ROOT / "configs" / "alerts"
    dashboard_dir.mkdir(parents=True, exist_ok=True)
    alert_dir.mkdir(parents=True, exist_ok=True)

    for name in manifest["required_dashboards"]:
        uuid = dashboard_ids.get(name)
        if not uuid:
            unresolved.append({"kind": "dashboard", "name": name, "reason": "not found"})
            continue
        response = await client.call_tool(
            "signoz_get_dashboard",
            {"uuid": uuid},
            tool=tools["signoz_get_dashboard"],
            search_context=f"Export the complete reviewed dashboard configuration for {name}.",
        )
        payload = find_payload(response, {"title", "layout", "widgets"})
        if payload is None:
            unresolved.append({"kind": "dashboard", "name": name, "reason": "response did not contain a complete payload"})
            continue
        path = dashboard_dir / f"{safe_filename(name)}.json"
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        written.append({"kind": "dashboard", "name": name, "id": uuid, "path": str(path.relative_to(ROOT)), "sha256": sha256(path)})

    for name in manifest["required_alerts"]:
        rule_id = alert_ids.get(name)
        if not rule_id:
            unresolved.append({"kind": "alert", "name": name, "reason": "not found"})
            continue
        response = await client.call_tool(
            "signoz_get_alert",
            {"ruleId": rule_id},
            tool=tools["signoz_get_alert"],
            search_context=f"Export the complete reviewed alert-rule configuration for {name}.",
        )
        payload = find_payload(response, {"ruleType"})
        if payload is None:
            unresolved.append({"kind": "alert", "name": name, "reason": "response did not contain a complete payload"})
            continue
        path = alert_dir / f"{safe_filename(name)}.json"
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        written.append({"kind": "alert", "name": name, "id": rule_id, "path": str(path.relative_to(ROOT)), "sha256": sha256(path)})

    export_manifest = {
        "schema_version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "protocol_version": client.negotiated_protocol,
        "server_info": client.server_info,
        "written": written,
        "unresolved": unresolved,
        "status": "complete" if not unresolved else "incomplete",
    }
    path = ROOT / "configs" / "signoz" / "live-export-manifest.json"
    path.write_text(json.dumps(export_manifest, indent=2, sort_keys=True) + "\n")
    print(json.dumps(export_manifest, indent=2))
    return 0 if not unresolved else 2


async def apply_command() -> int:
    client, tools, _ = await initialized()
    missing = {"signoz_create_dashboard", "signoz_create_alert"} - set(tools)
    if missing:
        raise MCPError(f"Asset creation tools unavailable: {', '.join(sorted(missing))}")

    dashboard_files = sorted((ROOT / "configs" / "dashboards").glob("*.json"))
    alert_files = sorted((ROOT / "configs" / "alerts").glob("*.json"))
    if not dashboard_files and not alert_files:
        print("No verified JSON assets found. Create assets in the running SigNoz version, then run `make signoz-export`.")
        return 2

    created: list[dict[str, str]] = []
    for path in dashboard_files:
        payload = json.loads(path.read_text())
        required = {"title", "layout", "widgets"}
        if not required <= set(payload):
            raise ValueError(f"{path} is not an MCP dashboard payload; missing {sorted(required - set(payload))}")
        result = await client.call_tool(
            "signoz_create_dashboard",
            payload,
            tool=tools["signoz_create_dashboard"],
            search_context=f"Create reviewed TraceDrill dashboard from {path.name}.",
        )
        if result.get("is_error"):
            raise MCPError(f"Dashboard creation failed for {path.name}: {serialized(result)[:500]}")
        created.append({"kind": "dashboard", "file": str(path.relative_to(ROOT))})

    for path in alert_files:
        payload = json.loads(path.read_text())
        if "ruleType" not in payload:
            raise ValueError(f"{path} is not an MCP alert-rule payload; ruleType is missing")
        result = await client.call_tool(
            "signoz_create_alert",
            payload,
            tool=tools["signoz_create_alert"],
            search_context=f"Create reviewed TraceDrill alert from {path.name}.",
        )
        if result.get("is_error"):
            raise MCPError(f"Alert creation failed for {path.name}: {serialized(result)[:500]}")
        created.append({"kind": "alert", "file": str(path.relative_to(ROOT))})

    print(json.dumps({"created": created}, indent=2))
    return 0




def creation_guide() -> str:
    return """# TraceDrill SigNoz Asset Creation Guide

Run `make demo` or `make certification` with OTLP enabled first so SigNoz can discover the TraceDrill metrics and attributes. Then give the following prompts to an AI client connected to the SigNoz MCP server. Review every query and threshold before approval.

## Dashboards

> Confirm the TraceDrill metrics and services are sending data. Create exactly three dashboards named `TraceDrill Health`, `TraceDrill Agent Engineering`, and `TraceDrill Incident and Replay`. Use Query Builder v5. Health must show run count by outcome, run-duration p50/p95, contract violations by contract name, tool failures by tool name, and active alerts. Agent Engineering must show tool-duration p95, attempt counts by fault type, error types from spans/logs, evidence score, tokens, and recovery count. Incident and Replay must show failed operations, trace and log evidence, policy version, fault type, contract violations, and before/after run duration. Do not add run IDs, trace IDs, ticket IDs, prompts, or error messages as metric labels.

## Alerts

> Confirm the TraceDrill custom metrics exist, then create exactly four threshold alerts named `TraceDrill Contract Violation`, `TraceDrill Retry Storm`, `TraceDrill Tool Latency`, and `TraceDrill Failed Run Ratio`. Use short demo-safe evaluation windows. Contract Violation should fire when `tracedrill.contract.violation.count` is greater than 0. Retry Storm should fire when summed `tracedrill.tool.attempt.count` for failed attempts is greater than 2. Tool Latency should fire when p95 `tracedrill.tool.duration` is greater than 0.2 seconds. Failed Run Ratio should compare failed and total `tracedrill.run.count` and fire above 20 percent. Use only bounded labels such as scenario, outcome, policy_version, fault_type, contract_name, tool_name, and result. Do not create a notification channel unless I explicitly approve it.

After the assets are created and reviewed:

```bash
make signoz-verify
make signoz-export
make live-certification
```
"""


def guide_command(output: Path) -> int:
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(creation_guide())
    try:
        shown = str(output.relative_to(ROOT))
    except ValueError:
        shown = str(output)
    print(json.dumps({"written": shown}, indent=2))
    return 0

async def main_async(args: argparse.Namespace) -> int:
    if args.command == "inspect":
        return await inspect_command(args.output)
    if args.command == "snapshot":
        return await snapshot_command()
    if args.command == "verify":
        return await verify_command(args.output)
    if args.command == "export":
        return await export_command()
    if args.command == "apply":
        return await apply_command()
    if args.command == "guide":
        return guide_command(args.output)
    raise ValueError(args.command)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect, export and verify TraceDrill assets through SigNoz MCP")
    sub = parser.add_subparsers(dest="command", required=True)
    inspect_parser = sub.add_parser("inspect", help="Show negotiated protocol, tools, schemas and resources")
    inspect_parser.add_argument("--output", type=Path)
    sub.add_parser("snapshot", help="Save live dashboard/alert schema resources")
    verify_parser = sub.add_parser("verify", help="Verify tools, metrics, dashboards, alerts and alert history")
    verify_parser.add_argument("--output", type=Path, default=ROOT / "artifacts" / "signoz-verification.json")
    sub.add_parser("export", help="Export the reviewed live dashboards and alert rules into version-controlled JSON")
    sub.add_parser("apply", help="Apply reviewed MCP-compatible dashboard/alert JSON payloads")
    guide_parser = sub.add_parser("guide", help="Write exact prompts for creating the required assets through a connected AI client")
    guide_parser.add_argument("--output", type=Path, default=ROOT / "artifacts" / "signoz-asset-creation.md")
    args = parser.parse_args()
    try:
        return asyncio.run(main_async(args))
    except (MCPError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
