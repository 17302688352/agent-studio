from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.models import Agent
from agent_studio.knowledge.bindings import bound_ids, save_bindings
from agent_studio.agents.schemas import (
    AgentCreate,
    AgentDraftRead,
    AgentDraftSave,
    AgentPage,
    AgentRead,
    AgentUpdate,
)
from agent_studio.models.service import get_model_option
from agent_studio.mcp.bindings import read_bindings, replace_bindings, validate_selection
from agent_studio.tools import get_available_tools
from agent_studio.skills.bindings import validate_skill_bindings


async def create_agent(
    session: AsyncSession,
    data: AgentCreate,
) -> AgentRead:
    async with session.begin():
        # 1. 使用 data 创建 Agent ORM 对象
        agent = Agent(
            name=data.name,
            description=data.description,
        )

        # 2. 添加到 session
        session.add(agent)

        # 3. 执行 flush，获取数据库生成的字段
        await session.flush()

        # 4. 将 ORM 对象转换为 AgentRead
        result = AgentRead.model_validate(agent)

    # 5. 返回创建结果
    return result


async def get_agent(
    session: AsyncSession,
    agent_id: UUID,
) -> AgentRead | None:
    # 1. 根据主键查询Agent
    stmt = select(Agent).where(
        Agent.id == agent_id,
    )
    agent = await session.scalar(stmt)

    # 2. 不存在时返回 None
    if agent is None:
        return None

    # 3. 转换为 AgentRead 并返回
    return AgentRead.model_validate(agent)


async def list_agents(
    session: AsyncSession,
    page: int,
    page_size: int,
) -> AgentPage:
    # 1. 计算 offset
    offset = (page - 1) * page_size

    count_stmt = select(func.count()).select_from(Agent)

    # 3. 获取 total
    total = await session.scalar(count_stmt) or 0

    # 4. 构建分页查询（与总数查询保持一致的过滤条件）
    stmt = (
        select(Agent)
        .order_by(Agent.created_at.desc(), Agent.id.desc())
        .offset(offset)
        .limit(page_size)
    )

    # 5. 获取当前页 Agent 数据
    result = await session.scalars(stmt)
    agents = result.all()

    # 6. 转换为 AgentRead 列表
    items = [AgentRead.model_validate(agent) for agent in agents]

    # 7. 返回 AgentPage
    return AgentPage(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


class AgentNotFoundError(Exception):
    pass


class AgentRevisionConflictError(Exception):
    pass


class AgentModelNotFoundError(Exception):
    pass


async def _raise_write_error(
    session: AsyncSession,
    agent_id: UUID,
) -> None:
    existing_id = await session.scalar(
        select(Agent.id).where(
            Agent.id == agent_id,
        )
    )
    if existing_id is None:
        raise AgentNotFoundError("Agent 不存在")
    raise AgentRevisionConflictError("Agent 版本冲突，请刷新后重试")


async def update_agent(
    session: AsyncSession,
    agent_id: UUID,
    data: AgentUpdate,
) -> AgentRead:
    # 1. 提取需要更新的字段
    changes = data.model_dump(
        exclude_unset=True,
        exclude={"revision"},
    )

    async with session.begin():
        # 2. 构造原子 UPDATE
        stmt = (
            update(Agent)
            .where(
                Agent.id == agent_id,
                Agent.revision == data.revision,
            )
            .values(
                **changes,
                revision=Agent.revision + 1,
            )
            .returning(Agent)
        )

        # 3. 执行更新，取得更新后的 Agent
        agent = await session.scalar(stmt)

        # 4. 如果没有匹配记录，区分不存在与版本冲突
        if agent is None:
            await _raise_write_error(session, agent_id)

        # 5. 转换成 AgentRead
        result = AgentRead.model_validate(agent)

    # 6. 返回结果
    return result


async def get_agent_draft(
    session: AsyncSession,
    agent_id: UUID,
) -> AgentDraftRead | None:
    # 共享锁覆盖草稿与授权的两次读取，不能把旧修订拼到新授权上。
    stmt = select(Agent).where(
        Agent.id == agent_id,
    ).with_for_update(read=True)
    agent = await session.scalar(stmt)

    # 2. 不存在时返回 None
    if agent is None:
        return None

    # 3. 构造 AgentDraftRead
    return AgentDraftRead(
        agent_id=agent.id,
        revision=agent.revision,
        draft=None if agent.draft_config is None else {
            **agent.draft_config, "mcp_tools": await read_bindings(session, agent_id),
            "knowledge_base_ids": await bound_ids(session, agent_id),
        },
    )


# 校验绑定与更新修订号共用一个事务，提交前策略行始终持有共享锁。
async def save_agent_draft(
    session: AsyncSession,
    agent_id: UUID,
    data: AgentDraftSave,
    *,
    available_tools: frozenset[str] | None = None,
) -> AgentDraftRead:
    # 1. 校验 model_key 是否属于可用模型
    if get_model_option(data.draft.model_key) is None:
        raise AgentModelNotFoundError("模型不存在或不可用")

    # 2. 将草稿转换为 JSON 兼容的字典
    draft_config = data.draft.model_dump(mode="json", exclude={"mcp_tools", "knowledge_base_ids"})
    local = get_available_tools(agent_id) if available_tools is None else available_tools

    # 3. 批量校验绑定，失败时保留原草稿与修订号
    async with session.begin():
        current = await session.scalar(select(Agent).where(
            Agent.id == agent_id, Agent.revision == data.revision,
        ).with_for_update())
        if current is None:
            await _raise_write_error(session, agent_id)
        previous = await read_bindings(session, agent_id)
        # 旧客户端省略该字段时保留授权。显式 [] 才表示全部撤销。
        selected = data.draft.mcp_tools if "mcp_tools" in data.draft.model_fields_set else previous
        await validate_selection(session, selected, previous, local, lock=True)
        existing_skills = {UUID(item["version_id"]) for item in (current.draft_config or {}).get("skills", [])}
        await validate_skill_bindings(
            session,
            version_ids=[binding.version_id for binding in data.draft.skills],
            # 编辑时允许先保存缺工具的技能，执行时由目录按实际可用工具过滤。
            retained=existing_skills,
        )

        # 4. 执行带 revision 条件的原子 UPDATE
        stmt = (
            update(Agent)
            .where(
                Agent.id == agent_id,
                Agent.revision == data.revision,
            )
            .values(
                draft_config=draft_config,
                revision=Agent.revision + 1,
            )
            .returning(Agent)
        )
        agent = await session.scalar(stmt)

        # 5. 判断是否存在版本冲突或资源不存在
        if agent is None:
            await _raise_write_error(session, agent_id)

        # 6. 同一事务替换授权。失败时 Agent 修订和绑定一起回滚。
        if selected != previous:
            await replace_bindings(session, agent_id, selected)
        knowledge_ids = await save_bindings(
            session, agent_id,
            data.draft.knowledge_base_ids if "knowledge_base_ids" in data.draft.model_fields_set else None,
        )
        result = AgentDraftRead(
            agent_id=agent.id,
            revision=agent.revision,
            draft={**agent.draft_config, "mcp_tools": selected, "knowledge_base_ids": knowledge_ids},
        )

    # 7. 返回结果
    return result


# 新建会话和 Turn 都先共享锁定 Agent。独占锁覆盖检查与级联删除，禁止期间插入新任务。
async def delete_agent(db: AsyncSession, agent_id: UUID, revision: int) -> None:
    from agent_studio.runtime.models import ConversationSession, Turn

    async with db.begin():
        agent = await db.scalar(select(Agent).where(Agent.id == agent_id).with_for_update())
        if not agent:
            raise AgentNotFoundError("智能体不存在")
        if agent.revision != revision:
            raise AgentRevisionConflictError("智能体已更新，请刷新后确认")
        active = await db.scalar(
            select(Turn.id).join(ConversationSession)
            .where(ConversationSession.agent_id == agent_id, Turn.status.in_(["pending", "running"]))
            .limit(1)
        )
        if active:
            raise AgentRevisionConflictError("请等对话结束或停止运行后再删除")
        await db.delete(agent)
