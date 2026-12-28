"""草稿绑定的唯一存储是 agent_mcp_tools。目录刷新不能替用户更新授权版本。"""
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import and_, delete, insert, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.models import Agent
from agent_studio.mcp.catalog import build_model_tool_name
from agent_studio.mcp.models import AgentMCPTool as Grant, MCPServerRecord as Server, MCPToolRecord as Tool
from agent_studio.mcp.schemas import MCPBinding, MCPOption, MCPOptions
from agent_studio.tools import get_available_tools


class MCPBindingError(Exception):
    pass


# 编辑器只需要候选项，不下发连接、凭据引用或整批 JSON Schema。
async def list_options(db: AsyncSession, agent_id: UUID) -> MCPOptions:
    rows = await db.execute(
        select(Server.id, Server.name, Server.transport, Server.enabled, Server.last_error,
               Tool.name, Tool.definition_id, Tool.description)
        .join(Tool, Tool.server_id == Server.id).order_by(Server.name, Tool.name)
    )
    return MCPOptions(local_tools=sorted(get_available_tools(agent_id)), tools=[
        MCPOption(server_id=sid, server_name=label, transport=transport, enabled=enabled,
                  stale=bool(error), tool_name=name, definition_id=version, description=desc,
                  model_name=build_model_tool_name(sid, name))
        for sid, label, transport, enabled, error, name, version, desc in rows
    ])


async def read_bindings(db: AsyncSession, agent_id: UUID) -> list[MCPBinding]:
    rows = await db.scalars(select(Grant).where(Grant.agent_id == agent_id)
                            .order_by(Grant.server_id, Grant.tool_name))
    return [MCPBinding.model_validate(row, from_attributes=True) for row in rows]


# 和草稿 revision 一起提交。仅允许原样保留失效引用，新增和换版必须精确匹配当前可用目录。
async def validate_selection(
    db: AsyncSession, selected: Sequence[MCPBinding], previous: Sequence[MCPBinding],
    local: frozenset[str], *, lock: bool = False,
) -> frozenset[str]:
    if not selected:
        return local
    keys = {(b.server_id, b.tool_name) for b in selected}
    if len(keys) != len(selected):
        raise MCPBindingError("同一服务的工具不能重复授权")
    aliases = [b.skill_alias for b in selected if b.skill_alias]
    if len(aliases) != len(set(aliases)) or any(
        key.startswith("mcp_") or key in {"read_skill", "read_skill_resource"} for key in aliases
    ):
        raise MCPBindingError("技能映射名重复或使用了保留名称")
    if lock:
        # 管理端刷新、停用和删除都先独占服务行。按固定顺序锁定后再读目录。
        await db.execute(select(Server.id).where(Server.id.in_({b.server_id for b in selected}))
                         .order_by(Server.id).with_for_update(read=True))
    rows = await db.execute(
        select(Tool.server_id, Tool.name, Tool.definition_id).join(Server, Server.id == Tool.server_id)
        .where(tuple_(Tool.server_id, Tool.name).in_(keys), Server.enabled, Server.last_error.is_(None))
    )
    current = {(sid, name): version for sid, name, version in rows}
    names = set(local)
    for b in selected:
        if current.get((b.server_id, b.tool_name)) != b.definition_id:
            if lock and b not in previous:
                raise MCPBindingError(f"{b.tool_name} 不可用或定义已变化，请刷新并重新确认")
            continue
        names.add(build_model_tool_name(b.server_id, b.tool_name))
        if b.skill_alias:
            names.add(b.skill_alias)
    return frozenset(names)


async def replace_bindings(db: AsyncSession, agent_id: UUID, selected: Sequence[MCPBinding]) -> None:
    await db.execute(delete(Grant).where(Grant.agent_id == agent_id))
    if selected:
        await db.execute(insert(Grant), [dict(agent_id=agent_id, **b.model_dump()) for b in selected])


# 每次调用都基于数据库实时授权。停用、刷新失败、归档或同名重建时，连接查询自然无结果。
def granted(agent_id: UUID):
    return (
        select(Server, Tool, Grant)
        .join_from(Grant, Agent, Agent.id == Grant.agent_id)
        .join_from(Grant, Server, Server.id == Grant.server_id)
        .join_from(Grant, Tool, and_(Tool.server_id == Grant.server_id, Tool.name == Grant.tool_name,
                                    Tool.definition_id == Grant.definition_id))
        .where(Grant.agent_id == agent_id, Agent.archived_at.is_(None),
               Server.enabled, Server.last_error.is_(None))
    )
