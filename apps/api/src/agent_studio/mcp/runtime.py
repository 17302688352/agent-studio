import asyncio
import logging
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from agent_studio.config import MCPHTTPServer, RuntimeSettings
from agent_studio.mcp.adapter import MCPToolAdapter
from agent_studio.mcp.catalog import build_mcp_catalog
from agent_studio.mcp.client import MCPClient, MCPError
from agent_studio.mcp.http_client import StreamableHTTPClient
from agent_studio.tools import build_tool_registry, get_available_tools
from agent_studio.tools.registry import MCPOrigin, RegisteredTool, ToolRegistry

logger = logging.getLogger(__name__)

# 内置依赖查询服务的保留身份，不得由 HTTP 服务复用。
DEPENDENCY_SERVER_ID = UUID("70d97ea4-de52-41b1-8919-f860337e9336")


class MCPRuntime:
    """11.6 独立协议诊断使用的连接池。Studio 的运行授权由 dynamic.load_access 读取。"""

    def __init__(self) -> None:
        self.client = MCPClient()
        self._tools: dict[str, MCPToolAdapter] = {}
        self._http: dict[UUID, StreamableHTTPClient] = {}
        self._http_tools: dict[UUID, dict[str, MCPToolAdapter]] = {}

    # 每个服务独立发现，单个服务不可用时保留其他工具和普通对话。
    async def start(self, settings: RuntimeSettings) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(self._start_stdio(settings))
            for sid, config in settings.mcp_http_servers.items():
                if sid == DEPENDENCY_SERVER_ID:
                    logger.warning("Reserved MCP server id rejected")
                elif any(config.grants.values()):
                    group.create_task(self._start_http(sid, config, settings.mcp_loopback_port))

    async def _start_http(self, sid: UUID, config: MCPHTTPServer, port: int | None) -> None:
        client = StreamableHTTPClient(config, loopback_port=port)
        self._http[sid] = client
        try:
            raw = await client.start()
            allowed = frozenset((sid, name) for names in config.grants.values() for name in names)
            catalog = build_mcp_catalog(sid, raw, allowed)
            self._http_tools[sid] = {
                tool.remote_name: MCPToolAdapter(tool, client) for tool in catalog.values()
            }
        except (OSError, ValueError, MCPError, RuntimeError) as exc:
            logger.warning("MCP HTTP discovery failed server=%s type=%s", sid, type(exc).__name__)
            await client.close()
            self._http.pop(sid, None)

    async def _start_stdio(self, settings: RuntimeSettings) -> None:
        names = {name for granted in settings.mcp_grants.values() for name in granted}
        if not names:
            return
        try:
            await self.client.start()
            await self.client.discover(timeout=5)
            raw = await self.client.list_tools(timeout=5)
            catalog = build_mcp_catalog(
                DEPENDENCY_SERVER_ID,
                raw,
                frozenset((DEPENDENCY_SERVER_ID, name) for name in names),
            )
            self._tools = {
                tool.remote_name: MCPToolAdapter(tool, self.client, trusted_dependency=True)
                for tool in catalog.values()
            }
            if missing := names - self._tools.keys():
                logger.warning("MCP configured tools unavailable count=%d", len(missing))
        except (OSError, ValueError, MCPError, RuntimeError) as exc:
            logger.warning("MCP discovery failed type=%s", type(exc).__name__)
            await self.client.close()

    def authorized(self, names: frozenset[str]) -> dict[str, MCPToolAdapter]:
        if not self.client.connected:
            return {}
        return {key: tool for key, tool in self._tools.items() if key in names}

    # 已有快照可用于恢复连接。按服务和原名筛选，授权不能跨同名工具复用。
    def authorized_http(self, agent_id: UUID, settings: RuntimeSettings) -> dict[str, MCPToolAdapter]:
        result = {}
        for sid, tools in self._http_tools.items():
            config = settings.mcp_http_servers.get(sid)
            if not config or not self._http[sid].matches(config, settings.mcp_loopback_port):
                continue
            for name in config.grants.get(agent_id, ()):
                if name in tools:
                    result[tools[name].name] = tools[name]
        return result

    async def close(self) -> None:
        self._tools.clear()
        self._http_tools.clear()
        await asyncio.gather(self.client.close(), *(client.close() for client in self._http.values()))
        self._http.clear()


class RemoteTool(RegisteredTool, Protocol):
    @property
    def origin(self) -> MCPOrigin: ...


@dataclass(frozen=True)
class ToolAccess:
    local: frozenset[str]
    remote: dict[str, RemoteTool]
    aliases: dict[str, str]

    # 技能可以依赖已授权的模型名或显式业务映射，调用权限始终只看注册名。
    @property
    def dependencies(self) -> frozenset[str]:
        return self.local.union(self.aliases, (tool.name for tool in self.remote.values()))

    # 每轮创建注册表，只共享无激活状态的适配器，技能读取器随后按轮注册。
    def registry(self, *, override: RegisteredTool | None = None) -> ToolRegistry:
        registry = build_tool_registry(self.local)
        for tool in self.remote.values():
            adapter = override if override and override.name == tool.name else tool
            registry.register(adapter, origin=tool.origin)
        return registry

    def skill_prompt(self) -> str:
        if not self.aliases:
            return ""
        lines = [f"- {key} → {value}" for key, value in self.aliases.items()]
        return "\n\n技能中的业务工具请按以下映射调用右侧工具名：\n" + "\n".join(lines)


# 仅供独立协议诊断使用，环境中的测试授权不合并到 Studio。
def resolve_tool_access(
    agent_id: UUID,
    runtime: MCPRuntime | None,
    settings: RuntimeSettings | None = None,
) -> ToolAccess:
    settings = settings or RuntimeSettings()
    local = get_available_tools(agent_id, settings=settings)
    grants = settings.mcp_grants.get(agent_id, frozenset())
    remote = runtime.authorized(grants) if runtime else {}
    aliases = {
        key: remote[name].name
        for key, name in settings.mcp_skill_aliases.items()
        if key not in local and name in remote
    }
    if runtime:
        remote.update(runtime.authorized_http(agent_id, settings))
    return ToolAccess(local, remote, aliases)
