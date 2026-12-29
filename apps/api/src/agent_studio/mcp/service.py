"""MCP 管理面的短事务。所有网络操作由 operations 在事务外执行。"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.models import Agent
from agent_studio.mcp.models import AgentMCPTool, MCPServerRecord, MCPToolRecord
from agent_studio.mcp.schemas import (
    CatalogDiff, Problem, RefreshResult, ServerCreate, ServerDetail, ServerPage,
    ServerRead, ServerSummary, ServerUpdate, ToolDefinition, ToolRead, ToolReference,
)


class ManagementError(Exception):
    def __init__(self, status: int, code: str, message: str, revision: int | None = None):
        self.status = status
        self.problem = Problem(code=code, message=message, revision=revision)
        super().__init__(message)


# 所有目录写入先锁同一条服务记录。等待并发提交后再次取值，绕开 ORM 身份映射的旧缓存。
async def _server(
    db: AsyncSession, sid: UUID, revision: int | None = None, *, write: bool = False,
) -> MCPServerRecord:
    statement = (
        select(MCPServerRecord).where(MCPServerRecord.id == sid)
        .with_for_update(read=not write).execution_options(populate_existing=True)
    )
    row = await db.scalar(statement)
    if row is None:
        raise ManagementError(404, "MCP_NOT_FOUND", "MCP 服务不存在")
    if revision is not None and row.revision != revision:
        raise ManagementError(409, "MCP_REVISION_CONFLICT", "服务已更新，请重新加载", row.revision)
    return row


async def _tools(db: AsyncSession, sid: UUID) -> list[MCPToolRecord]:
    result = await db.scalars(
        select(MCPToolRecord).where(MCPToolRecord.server_id == sid)
        .order_by(MCPToolRecord.name).execution_options(populate_existing=True)
    )
    return list(result)


# 交给外部操作的是纯数据快照，离开作用域即归还连接。
async def read_server(
    db: AsyncSession, sid: UUID, revision: int | None = None,
) -> ServerDetail:
    async with db.begin():
        row = await _server(db, sid, revision)
        if revision is not None and not row.enabled:
            raise ManagementError(409, "MCP_DISABLED", "请先启用服务", row.revision)
        return ServerDetail(
            **ServerRead.model_validate(row).model_dump(),
            tools=[ToolRead.model_validate(t) for t in await _tools(db, sid)],
        )


async def list_servers(db: AsyncSession, page: int, page_size: int) -> ServerPage:
    # 列表只取服务与工具数，不读取所有 JSON Schema。
    count = select(func.count()).where(MCPToolRecord.server_id == MCPServerRecord.id).scalar_subquery()
    async with db.begin():
        total = await db.scalar(select(func.count()).select_from(MCPServerRecord))
        rows = await db.execute(
            select(MCPServerRecord, count)
            .order_by(MCPServerRecord.created_at.desc(), MCPServerRecord.id)
            .offset((page - 1) * page_size).limit(page_size)
        )
        items = [ServerSummary(**ServerRead.model_validate(r).model_dump(), tool_count=n) for r, n in rows]
        return ServerPage(items=items, page=page, page_size=page_size, total=total)


# 名称唯一性由数据库兜底，两个请求同时创建也只能有一个成功。
async def save_server(db: AsyncSession, data: ServerCreate, sid: UUID | None = None) -> ServerRead:
    try:
        async with db.begin():
            values = data.model_dump(exclude={"revision"})
            if isinstance(data, ServerUpdate) and sid is not None:
                row = await _server(db, sid, data.revision, write=True)
                if (row.transport, row.target, row.credential_ref) != (
                    data.transport, data.target, data.credential_ref,
                ):
                    # 目标或身份变化时清空目录，旧引用保留但不能沿用。
                    await db.execute(delete(MCPToolRecord).where(MCPToolRecord.server_id == sid))
                    row.discovered_at = row.last_error = None
                for key, value in values.items():
                    setattr(row, key, value)
                row.revision += 1
            else:
                # 仅写应用角色允许创建的列，首次发现前不写同步状态。
                row = await db.scalar(insert(MCPServerRecord).values(**values).returning(MCPServerRecord))
            await db.flush()
            return ServerRead.model_validate(row)
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise ManagementError(409, "MCP_NAME_CONFLICT", "已存在同名服务") from None


async def set_enabled(db: AsyncSession, sid: UUID, revision: int, enabled: bool) -> ServerRead:
    async with db.begin():
        row = await _server(db, sid, revision, write=True)
        if row.enabled != enabled:
            row.enabled = enabled
            row.revision += 1
        return ServerRead.model_validate(row)


# 引用保留当时确认的版本，即使旧工具已不存在也能定位到受影响的 Agent。
async def references(db: AsyncSession, sid: UUID) -> list[ToolReference]:
    async with db.begin():
        row = await _server(db, sid)
        versions = {t.name: t.definition_id for t in await _tools(db, sid)}
        bindings = await db.execute(
            select(AgentMCPTool, Agent.name).join(Agent, Agent.id == AgentMCPTool.agent_id)
            .where(AgentMCPTool.server_id == sid)
            .order_by(AgentMCPTool.agent_id, AgentMCPTool.tool_name)
        )
        result = []
        for ref, agent_name in bindings:
            if ref.tool_name not in versions:
                state = "removed"
            elif versions[ref.tool_name] != ref.definition_id:
                state = "changed"
            elif not row.enabled:
                state = "disabled"
            elif row.last_error:
                state = "stale"
            else:
                state = "current"
            result.append(ToolReference(
                agent_name=agent_name,
                agent_id=ref.agent_id, tool_name=ref.tool_name, definition_id=ref.definition_id, state=state,
            ))
        return result


async def delete_server(db: AsyncSession, sid: UUID, revision: int) -> None:
    async with db.begin():
        await _server(db, sid, revision, write=True)
        # FOR UPDATE 同时排斥新增引用的外键键共享锁。外键 RESTRICT 再兜底。
        if await db.scalar(select(AgentMCPTool.agent_id).where(AgentMCPTool.server_id == sid).limit(1)):
            raise ManagementError(409, "MCP_REFERENCED", "服务仍被 Agent 引用，请先解除绑定")
        await db.execute(delete(MCPServerRecord).where(MCPServerRecord.id == sid))


def compare_catalog(old: list[ToolRead], new: list[ToolDefinition]) -> CatalogDiff:
    before = {tool.name: tool.fingerprint for tool in old}
    after = {tool.name: tool.fingerprint for tool in new}
    common = before.keys() & after.keys()
    return CatalogDiff(
        added=sorted(after.keys() - before.keys()),
        removed=sorted(before.keys() - after.keys()),
        changed=sorted(name for name in common if before[name] != after[name]),
        unchanged=sorted(name for name in common if before[name] == after[name]),
    )


# 失败也必须检查原修订号。晚到的失败不能把别人刚刷新的目录标成失效。
async def mark_failed(db: AsyncSession, snapshot: ServerRead, code: str) -> int:
    async with db.begin():
        row = await _server(db, snapshot.id, snapshot.revision, write=True)
        row.last_error = code
        row.revision += 1
        return row.revision


# 第二次短事务原子提交目录与修订号，任何一项失败都回滚整批变化。
async def publish_catalog(
    db: AsyncSession, snapshot: ServerDetail, tools: list[ToolDefinition],
) -> RefreshResult:
    diff = compare_catalog(snapshot.tools, tools)
    async with db.begin():
        row = await _server(db, snapshot.id, snapshot.revision, write=True)
        previous = {item.name: item for item in await _tools(db, row.id)}
        for name in diff.removed:
            await db.delete(previous[name])
        current = []
        for tool in tools:
            record = previous.get(tool.name)
            if record is None:
                record = MCPToolRecord(server_id=row.id, **tool.model_dump())
                db.add(record)
            elif record.fingerprint != tool.fingerprint:
                record.input_schema = tool.input_schema
                record.description = tool.description
                record.fingerprint = tool.fingerprint
                record.definition_id = uuid4()
            current.append(record)
        row.discovered_at = datetime.now(UTC)
        row.last_error = None
        row.revision += 1
        await db.flush()
        return RefreshResult(
            server=ServerDetail(
                **ServerRead.model_validate(row).model_dump(),
                tools=[ToolRead.model_validate(t) for t in current],
            ),
            diff=diff,
        )
