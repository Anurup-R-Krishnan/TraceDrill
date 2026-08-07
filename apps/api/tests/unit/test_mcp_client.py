from __future__ import annotations

import json

import httpx
import pytest

from tracedrill.infrastructure.mcp_client import MCPToolSchemaError, SigNozMCPClient


@pytest.mark.asyncio
async def test_streamable_http_negotiation_tools_and_resources():
    seen_protocol_header: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode())
        method = payload["method"]
        seen_protocol_header.append(request.headers.get("MCP-Protocol-Version"))
        if method == "initialize":
            return httpx.Response(
                200,
                headers={"content-type": "application/json", "Mcp-Session-Id": "session-1"},
                json={
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {"tools": {}, "resources": {}},
                        "serverInfo": {"name": "fake-signoz", "version": "1.0"},
                    },
                },
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            body = {
                "jsonrpc": "2.0",
                "id": payload["id"],
                "result": {
                    "tools": [
                        {
                            "name": "signoz_get_trace_details",
                            "inputSchema": {
                                "type": "object",
                                "required": ["traceId"],
                                "properties": {"traceId": {"type": "string"}},
                            },
                        }
                    ]
                },
            }
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=f"event: message\ndata: {json.dumps(body)}\n\n",
            )
        if method == "resources/list":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"resources": [{"uri": "signoz://alert/instructions"}]},
                },
            )
        if method == "resources/read":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"contents": [{"uri": payload["params"]["uri"], "text": "schema"}]},
                },
            )
        raise AssertionError(method)

    client = SigNozMCPClient(
        "http://mcp.test/mcp",
        protocol_versions=["2025-11-25"],
        transport=httpx.MockTransport(handler),
    )
    initialized = await client.initialize()
    tools = await client.list_tools()
    resources = await client.list_resources()
    contents = await client.read_resource("signoz://alert/instructions")

    assert initialized["protocol_version"] == "2025-11-25"
    assert client.session_id == "session-1"
    assert tools[0]["name"] == "signoz_get_trace_details"
    assert resources[0]["uri"] == "signoz://alert/instructions"
    assert contents[0]["text"] == "schema"
    assert "2025-11-25" in seen_protocol_header[2:]


def test_tool_schema_validation_rejects_missing_required_field():
    tool = {
        "name": "signoz_get_trace_details",
        "inputSchema": {
            "type": "object",
            "required": ["traceId"],
            "properties": {"traceId": {"type": "string"}},
        },
    }
    with pytest.raises(MCPToolSchemaError):
        SigNozMCPClient.validate_tool_arguments(tool, {})
