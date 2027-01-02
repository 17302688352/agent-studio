"""按 Turn 装配目录，真正选中某个工具时才建立连接。"""
from collections.abc import Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent_studio.mcp.bindings import granted
from agent_studio.mcp.catalog import build_model_tool_name
from agent_studio.mcp.models import AgentMCPTool
from agent_studio.mcp.operations import open_catalog
from agent_studio.mcp.runtime import ToolAccess
from agent_studio.mcp.schemas import MCPBinding, ServerDetail, ServerRead, ToolRead
from agent_studio.mcp.service import ManagementError
from agent_studio.tools.registry import MCPOrigin, ToolExecutionError


@dataclass(frozen=True)
class BoundTool:
    agent_id: UUID
    factory: async_sessionmaker[AsyncSession]
    server: ServerRead
    tool: ToolRead
    skill_alias: str | None
    read_only = False  # 第三方操作不自动重试

    @property
    def name(self) -> str:
        return build_model_tool_name(self.server.id, self.tool.name)

    @property
    def description(self) -> str:
        return self.tool.description

    @property
    def origin(self) -> MCPOrigin:
        return MCPOrigin(self.server.id, self.tool.name, self.server.transport,
                         self.server.name, self.tool.definition_id)

    def input_schema(self) -> dict[str, Any]:
        return self.tool.input_schema

    # 每个并发工具自取短会话。不能复用执行器写 SSE 事件的 AsyncSession。
    async def check_grant(self) -> None:
        query = granted(self.agent_id).with_only_columns(AgentMCPTool.agent_id).where(
            AgentMCPTool.server_id == self.server.id,
            AgentMCPTool.tool_name == self.tool.name,
            AgentMCPTool.definition_id == self.tool.definition_id,
            AgentMCPTool.skill_alias == self.skill_alias,
        )
        async with self.factory() as db:
            if await db.scalar(query) is None:
                raise ToolExecutionError("TOOL_FORBIDDEN", "MCP 授权已撤销、服务不可用或工具版本已变化")

    # 一次业务调用可在同一条连接内翻页。只开放已授权、指纹匹配的工具，每次 RPC 前重查权限。
    @asynccontextmanager
    async def connect(self):
        await self.check_grant()
        snapshot = ServerDetail(**self.server.model_dump(), tools=[self.tool])
        try:
            async with open_catalog(snapshot) as (definitions, adapters, _):
                live = next((d for d in definitions if d.name == self.tool.name), None)
                if live is None or live.fingerprint != self.tool.fingerprint:
                    raise ToolExecutionError("MCP_REVIEW_REQUIRED", "远端工具已变化，请刷新目录并重新确认授权")

                async def call(arguments: str) -> Mapping[str, object]:
                    await self.check_grant()
                    return await adapters[self.tool.name].invoke(arguments)

                yield call
        except ManagementError as exc:
            raise ToolExecutionError(exc.problem.code, exc.problem.message) from exc

    async def invoke(self, arguments: str) -> Mapping[str, object]:
        async with self.connect() as call:
            return await call(arguments)


# 已确认的草稿快照和实时授权取交集。本轮不追加新权限，映射名也不能单独变成可调用工具。
async def load_access(
    factory: async_sessionmaker[AsyncSession], agent_id: UUID,
    bindings: tuple[MCPBinding, ...], local: frozenset[str],
) -> ToolAccess:
    access = ToolAccess(local, {}, {})
    if not bindings:
        return access
    async with factory() as db:
        rows = (await db.execute(granted(agent_id))).all()
    for server, tool, grant in rows:
        if MCPBinding.model_validate(grant, from_attributes=True) not in bindings:
            continue
        bound = BoundTool(agent_id, factory, ServerRead.model_validate(server),
                          ToolRead.model_validate(tool), grant.skill_alias)
        access.remote[bound.name] = bound
        if grant.skill_alias and grant.skill_alias not in local:
            access.aliases[grant.skill_alias] = bound.name
    return access
