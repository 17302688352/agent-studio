import logging
from dataclasses import dataclass
from uuid import UUID

from agent_studio.config import RuntimeSettings
from agent_studio.mcp.adapter import MCPToolAdapter
from agent_studio.mcp.catalog import build_mcp_catalog
from agent_studio.mcp.client import MCPClient, MCPError
from agent_studio.tools import build_tool_registry, get_available_tools
from agent_studio.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# 配置入口只连接内置依赖查询服务。此身份与服务展示名称、子进程 PID 无关。
DEPENDENCY_SERVER_ID = UUID("70d97ea4-de52-41b1-8919-f860337e9336")


class MCPRuntime:
    """API 进程拥有连接，Turn 只借用已发现的工具。"""

    def __init__(self) -> None:
        self.client = MCPClient()
        self._tools: dict[str, MCPToolAdapter] = {}

    # 启动时只编译显式配置过的工具。服务不可用时不影响本地工具和普通对话。
    async def start(self, settings: RuntimeSettings) -> None:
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
            await self.close()

    def authorized(self, names: frozenset[str]) -> dict[str, MCPToolAdapter]:
        if not self.client.connected:
            return {}
        return {key: tool for key, tool in self._tools.items() if key in names}

    async def close(self) -> None:
        self._tools.clear()
        await self.client.close()


@dataclass(frozen=True)
class ToolAccess:
    local: frozenset[str]
    remote: dict[str, MCPToolAdapter]
    aliases: dict[str, str]

    # 技能可以依赖已授权的模型名或显式业务映射，调用权限始终只看注册名。
    @property
    def dependencies(self) -> frozenset[str]:
        return self.local.union(self.aliases, (tool.name for tool in self.remote.values()))

    # 每轮创建注册表，只共享无激活状态的适配器，技能读取器随后按轮注册。
    def registry(self) -> ToolRegistry:
        registry = build_tool_registry(self.local)
        for tool in self.remote.values():
            registry.register(tool, origin=tool.origin)
        return registry

    def skill_prompt(self) -> str:
        if not self.aliases:
            return ""
        lines = [f"- {key} → {value}" for key, value in self.aliases.items()]
        return "\n\n技能中的业务工具请按以下映射调用右侧工具名：\n" + "\n".join(lines)


# 保存草稿、检查依赖与每轮执行共用权限计算。旧技能优先使用已授权的本地实现。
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
    return ToolAccess(local, remote, aliases)
