from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter

from tracedrill.infrastructure.mcp_client import MCPError, SigNozMCPClient
from tracedrill.settings import get_settings

router = APIRouter(tags=["health"])

CORE_EVIDENCE_TOOLS = {
    "signoz_get_trace_details",
    "signoz_search_logs",
    "signoz_query_metrics",
}
ASSET_TOOLS = {
    "signoz_list_dashboards",
    "signoz_create_dashboard",
    "signoz_list_alert_rules",
    "signoz_create_alert",
}


def _client() -> SigNozMCPClient:
    settings = get_settings()
    return SigNozMCPClient(
        settings.mcp_url,
        settings.signoz_api_key,
        timeout_seconds=settings.mcp_timeout_seconds,
    )


@router.get("/api/health")
async def health() -> dict[str, object]:
    settings = get_settings()
    client = _client()
    live, ready = await asyncio.gather(client.health(), client.health(readiness=True))
    return {
        "status": "ok",
        "service": "tracedrill-api",
        "version": settings.service_version,
        "environment": settings.environment,
        "otel_exporter": settings.otel_exporter,
        "mcp_liveness": live,
        "mcp_readiness": ready,
    }


@router.get("/api/integrations/signoz")
async def signoz_integration() -> dict[str, Any]:
    client = _client()
    live, ready = await asyncio.gather(client.health(), client.health(readiness=True))
    if not live:
        return {
            "status": "unavailable",
            "mcp_liveness": False,
            "mcp_readiness": False,
            "protocol_version": None,
            "server_info": {},
            "tools": [],
            "resources": [],
            "missing_core_tools": sorted(CORE_EVIDENCE_TOOLS),
            "missing_asset_tools": sorted(ASSET_TOOLS),
            "message": "SigNoz MCP liveness probe is unreachable.",
        }

    try:
        snapshot = await client.capability_snapshot()
    except MCPError as exc:
        return {
            "status": "degraded",
            "mcp_liveness": live,
            "mcp_readiness": ready,
            "protocol_version": None,
            "server_info": {},
            "tools": [],
            "resources": [],
            "missing_core_tools": sorted(CORE_EVIDENCE_TOOLS),
            "missing_asset_tools": sorted(ASSET_TOOLS),
            "message": f"MCP initialization failed: {str(exc)[:300]}",
        }

    tool_names = sorted(item.get("name", "") for item in snapshot["tools"] if item.get("name"))
    resource_uris = sorted(item.get("uri", "") for item in snapshot["resources"] if item.get("uri"))
    missing_core = sorted(CORE_EVIDENCE_TOOLS - set(tool_names))
    missing_assets = sorted(ASSET_TOOLS - set(tool_names))
    status = "ready" if ready and not missing_core else "degraded"
    return {
        "status": status,
        "mcp_liveness": live,
        "mcp_readiness": ready,
        "protocol_version": snapshot.get("protocol_version"),
        "server_info": snapshot.get("server_info", {}),
        "tools": tool_names,
        "resources": resource_uris,
        "missing_core_tools": missing_core,
        "missing_asset_tools": missing_assets,
        "message": (
            "Core evidence tools are available."
            if not missing_core
            else "MCP is reachable, but one or more core evidence tools are missing."
        ),
    }
