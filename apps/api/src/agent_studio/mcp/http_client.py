"""管理一个受信 HTTP 端点的工具目录、连接池与故障恢复。"""

import asyncio
from copy import deepcopy
from typing import Any, Literal

from mcp.shared.inbound import (
    encode_header_value,
    find_invalid_x_mcp_header,
    mcp_param_headers,
    x_mcp_header_map,
)

from agent_studio.config import MCPHTTPServer
from agent_studio.mcp.client import (
    MCPAuthorizationError,
    MCPClientUnavailableError,
    MCPError,
    MCPOutcomeUnknownError,
    current_tool_rpc,
)
from agent_studio.mcp.http_transport import HTTPTransport, INITIALIZE_VERSION
from agent_studio.mcp.protocol import PROTOCOL_VERSION


class StreamableHTTPClient:
    transport: Literal["http"] = "http"

    def __init__(self, config: MCPHTTPServer, *, loopback_port: int | None = None):
        self._transport = HTTPTransport(config, loopback_port)
        self._lock = asyncio.Lock()
        self._tools: dict[str, dict[str, Any]] = {}
        self._ready = False
        self._closed = False
        self._generation = 0

    @property
    def connected(self) -> bool:
        return self._ready and not self._closed

    @property
    def protocol_version(self) -> str:
        return self._transport.protocol_version

    # 地址、凭据引用或本机许可变化时，旧连接不能承接新配置的请求。
    def matches(self, config: MCPHTTPServer, port: int | None) -> bool:
        current = self._transport.config
        return (current.url == config.url and current.credential_ref == config.credential_ref
                and self._transport.loopback_port == port)

    # 仅在对端明确不支持 server/discover 时改用初始化握手，鉴权失败和断线不降级。
    async def discover(self) -> dict[str, Any]:
        try:
            result = await self._transport.post("server/discover", {})
        except MCPError as exc:
            if exc.code != -32601:
                raise
            self._transport.protocol_version = INITIALIZE_VERSION
            result = await self._transport.post("initialize", {
                "protocolVersion": INITIALIZE_VERSION,
                "clientInfo": {"name": "agent-studio", "version": "0.1.0"},
                "capabilities": {},
            })
            if result.get("protocolVersion") != INITIALIZE_VERSION:
                raise ValueError("Incompatible MCP protocol version")
        else:
            versions = result.get("supportedVersions")
            if not isinstance(versions, list) or PROTOCOL_VERSION not in versions:
                raise ValueError("Incompatible MCP protocol version")
        capabilities = result.get("capabilities")
        if not isinstance(capabilities, dict) or not isinstance(capabilities.get("tools"), dict):
            raise ValueError("Missing MCP tools capability")
        if self.protocol_version == INITIALIZE_VERSION:
            await self._transport.post("notifications/initialized", {})
        return result

    # 按页列举。只有完整目录才能成为后续工具调用的校验依据。
    async def list_tools(self) -> list[dict[str, Any]]:
        params = {}
        tools = {}
        for _ in range(8):
            result = await self._transport.post("tools/list", params)
            if not isinstance(result.get("tools"), list):
                raise ValueError("Invalid MCP tool list")
            for item in result["tools"]:
                if not isinstance(item, dict):
                    raise ValueError("Invalid MCP tool")
                name, schema = item.get("name"), item.get("inputSchema")
                if not isinstance(name, str) or not name.strip() or name in tools:
                    raise ValueError("Invalid or duplicate MCP tool name")
                if not isinstance(schema, dict):
                    raise ValueError("Invalid MCP tool schema")
                if find_invalid_x_mcp_header(schema) is not None:
                    continue
                tools[name] = item
            cursor = result.get("nextCursor")
            if cursor is None:
                return list(tools.values())
            if not isinstance(cursor, str) or not cursor:
                raise ValueError("Invalid MCP cursor")
            params = {"cursor": cursor}
        raise ValueError("MCP tool listing exceeded page limit")

    # 并发恢复只做一次发现。目录变更不能让旧注册表悄悄调用新定义。
    async def _ensure_ready(self) -> None:
        async with self._lock:
            if self._closed:
                raise MCPClientUnavailableError("MCP client closed")
            if self._ready:
                return
            await self._transport.connect()
            await self.discover()
            tools = {tool["name"]: tool for tool in await self.list_tools()}
            if self._generation and self._tools != tools:
                raise MCPClientUnavailableError("MCP catalog changed, refresh required")
            self._tools = tools
            self._generation += 1
            self._ready = True

    async def start(self, *, timeout: float = 15) -> list[dict[str, Any]]:
        async with asyncio.timeout(timeout):
            await self._ensure_ready()
            return deepcopy(list(self._tools.values()))

    # 只为下一次新调用重建连接。本次发送失败绝不在这里重放 tools/call。
    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None, *, timeout: float = 30,
    ) -> dict[str, Any]:
        current_tool_rpc.set(None)
        generation = self._generation
        try:
            async with asyncio.timeout(timeout):
                await self._ensure_ready()
                generation = self._generation
                if name not in self._tools:
                    raise MCPError(-32602, "Unknown MCP tool")
                schema = self._tools[name]["inputSchema"]
                args = arguments or {}
                headers = mcp_param_headers(x_mcp_header_map(schema), args)
                headers["Mcp-Name"] = encode_header_value(name)
                return await self._transport.post(
                    "tools/call", {"name": name, "arguments": args}, headers=headers,
                )
        except (TimeoutError, asyncio.CancelledError, MCPClientUnavailableError,
                MCPAuthorizationError, MCPOutcomeUnknownError, OSError) as exc:
            # 旧请求的迟到故障不应使新连接再次失效。
            if generation == self._generation:
                self._ready = False
            if isinstance(exc, TimeoutError) and current_tool_rpc.get() is not None:
                raise MCPOutcomeUnknownError("MCP 请求超时，执行结果未知，请先核实对端状态") from None
            raise

    # 应用先停止使用者再关闭池。现代协议没有需要 DELETE 的远端会话。
    async def close(self) -> None:
        async with self._lock:
            self._closed = True
            self._ready = False
            self._tools.clear()
            await self._transport.close()
