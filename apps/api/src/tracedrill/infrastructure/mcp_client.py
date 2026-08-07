from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

import httpx


class MCPError(RuntimeError):
    pass


class MCPToolSchemaError(MCPError):
    pass


class SigNozMCPClient:
    """Minimal, defensive Streamable HTTP client for the SigNoz MCP server.

    The client intentionally discovers tools and resources at runtime because the
    SigNoz MCP tool catalog evolves independently from TraceDrill.
    """

    DEFAULT_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26")

    def __init__(
        self,
        url: str,
        api_key: str = "",
        timeout_seconds: float = 15.0,
        *,
        protocol_versions: Iterable[str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.url = url
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.protocol_versions = tuple(protocol_versions or self.DEFAULT_PROTOCOLS)
        self.transport = transport
        self.session_id: str | None = None
        self.negotiated_protocol: str | None = None
        self.server_info: dict[str, Any] = {}
        self.server_capabilities: dict[str, Any] = {}
        self._request_id = 0

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["SIGNOZ-API-KEY"] = self.api_key
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.negotiated_protocol:
            headers["MCP-Protocol-Version"] = self.negotiated_protocol
        return headers

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    @staticmethod
    def _decode_response(response: httpx.Response, request_id: int | None = None) -> dict[str, Any]:
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" not in content_type:
            return response.json()

        messages: list[dict[str, Any]] = []
        for line in response.text.splitlines():
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if not raw or raw == "[DONE]":
                continue
            try:
                decoded = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(decoded, dict):
                messages.append(decoded)

        if not messages:
            raise MCPError("MCP server returned an empty or undecodable event stream")
        if request_id is not None:
            for message in reversed(messages):
                if message.get("id") == request_id:
                    return message
        return messages[-1]

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        request_id = payload.get("id") if isinstance(payload.get("id"), int) else None
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self.transport,
        ) as client:
            response = await client.post(self.url, headers=self._headers(), json=payload)
        if response.status_code >= 400:
            raise MCPError(f"MCP HTTP {response.status_code}: {response.text[:500]}")
        if session := response.headers.get("Mcp-Session-Id"):
            self.session_id = session
        if not response.content:
            return {}
        decoded = self._decode_response(response, request_id=request_id)
        if "error" in decoded:
            raise MCPError(str(decoded["error"]))
        return decoded

    async def initialize(self) -> dict[str, Any]:
        errors: list[str] = []
        for protocol_version in self.protocol_versions:
            self.session_id = None
            self.negotiated_protocol = None
            try:
                response = await self._post(
                    {
                        "jsonrpc": "2.0",
                        "id": self._next_id(),
                        "method": "initialize",
                        "params": {
                            "protocolVersion": protocol_version,
                            "capabilities": {},
                            "clientInfo": {"name": "tracedrill", "version": "0.2.0"},
                        },
                    }
                )
                result = response.get("result")
                if not isinstance(result, dict):
                    raise MCPError("MCP initialize response had no result")
                self.negotiated_protocol = str(result.get("protocolVersion") or protocol_version)
                self.server_info = result.get("serverInfo") or {}
                self.server_capabilities = result.get("capabilities") or {}
                await self._post(
                    {
                        "jsonrpc": "2.0",
                        "method": "notifications/initialized",
                        "params": {},
                    }
                )
                return {
                    "protocol_version": self.negotiated_protocol,
                    "server_info": self.server_info,
                    "capabilities": self.server_capabilities,
                }
            except (MCPError, httpx.HTTPError, json.JSONDecodeError) as exc:
                errors.append(f"{protocol_version}: {type(exc).__name__}: {str(exc)[:180]}")
        raise MCPError("MCP initialization failed for every supported protocol: " + " | ".join(errors))

    async def list_tools(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {}
            if cursor:
                params["cursor"] = cursor
            response = await self._post(
                {"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/list", "params": params}
            )
            result = response.get("result", {})
            tools.extend(item for item in result.get("tools", []) if isinstance(item, dict))
            cursor = result.get("nextCursor")
            if not cursor:
                return tools

    async def list_resources(self) -> list[dict[str, Any]]:
        resources: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {}
            if cursor:
                params["cursor"] = cursor
            response = await self._post(
                {
                    "jsonrpc": "2.0",
                    "id": self._next_id(),
                    "method": "resources/list",
                    "params": params,
                }
            )
            result = response.get("result", {})
            resources.extend(item for item in result.get("resources", []) if isinstance(item, dict))
            cursor = result.get("nextCursor")
            if not cursor:
                return resources

    async def read_resource(self, uri: str) -> list[dict[str, Any]]:
        response = await self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "resources/read",
                "params": {"uri": uri},
            }
        )
        return [item for item in response.get("result", {}).get("contents", []) if isinstance(item, dict)]

    @staticmethod
    def validate_tool_arguments(tool: dict[str, Any], arguments: dict[str, Any]) -> None:
        schema = tool.get("inputSchema") or {}
        required = schema.get("required") or []
        missing = [field for field in required if field not in arguments]
        if missing:
            raise MCPToolSchemaError(
                f"Tool {tool.get('name', '<unknown>')} is missing required arguments: {', '.join(missing)}"
            )

        properties = schema.get("properties") or {}
        for name, value in arguments.items():
            expected = (properties.get(name) or {}).get("type")
            if expected == "string" and not isinstance(value, str):
                raise MCPToolSchemaError(f"Tool argument {name} must be a string")
            if expected == "boolean" and not isinstance(value, bool):
                raise MCPToolSchemaError(f"Tool argument {name} must be a boolean")
            if expected == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
                raise MCPToolSchemaError(f"Tool argument {name} must be an integer")
            if expected == "number" and (not isinstance(value, (int, float)) or isinstance(value, bool)):
                raise MCPToolSchemaError(f"Tool argument {name} must be numeric")
            if expected == "array" and not isinstance(value, list):
                raise MCPToolSchemaError(f"Tool argument {name} must be an array")
            if expected == "object" and not isinstance(value, dict):
                raise MCPToolSchemaError(f"Tool argument {name} must be an object")

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        tool: dict[str, Any] | None = None,
        search_context: str | None = None,
    ) -> dict[str, Any]:
        call_arguments = dict(arguments)
        if search_context and "searchContext" not in call_arguments:
            call_arguments["searchContext"] = search_context[:500]
        if tool is not None:
            self.validate_tool_arguments(tool, call_arguments)

        response = await self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": call_arguments},
            }
        )
        result = response.get("result", {})
        normalized: list[Any] = []
        structured = result.get("structuredContent")
        if structured is not None:
            normalized.append(structured)
        for item in result.get("content", []):
            if not isinstance(item, dict):
                normalized.append(item)
                continue
            text = item.get("text")
            if text:
                try:
                    normalized.append(json.loads(text))
                except json.JSONDecodeError:
                    normalized.append(text)
            elif item.get("resource") is not None:
                normalized.append(item["resource"])
            else:
                normalized.append(item)
        return {
            "is_error": bool(result.get("isError", False)),
            "content": normalized,
            "raw": result,
        }

    async def capability_snapshot(self) -> dict[str, Any]:
        initialization = await self.initialize()
        tools = await self.list_tools()
        resources: list[dict[str, Any]] = []
        if "resources" in self.server_capabilities:
            try:
                resources = await self.list_resources()
            except MCPError:
                resources = []
        return {
            **initialization,
            "tools": tools,
            "resources": resources,
        }

    async def health(self, *, readiness: bool = False) -> bool:
        base = self.url.rsplit("/mcp", 1)[0]
        health_url = f"{base}/readyz" if readiness else f"{base}/livez"
        headers = {"SIGNOZ-API-KEY": self.api_key} if self.api_key else {}
        try:
            async with httpx.AsyncClient(timeout=3.0, transport=self.transport) as client:
                response = await client.get(health_url, headers=headers)
            return response.status_code < 400
        except httpx.HTTPError:
            return False
