from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.debug import AgentDraftNotConfiguredError
from agent_studio.agents.models import Agent
from agent_studio.agents.service import (
    AgentNotFoundError,
    AgentRevisionConflictError,
    get_agent,
)

from agent_studio.runtime.models import (
    ConversationSession,
    Turn,
)

from agent_studio.runtime.schemas import (
    SessionCreate,
    SessionRead,
    SessionPage,
    TurnRead,
    TurnPage,
)


class SessionNotFoundError(Exception):
    pass


async def create_session(
    session: AsyncSession,
    agent_id: UUID,
    data: SessionCreate,
) -> SessionRead:
    async with session.begin():
        stmt = (
            select(Agent)
            .where(
                Agent.id == agent_id,
                Agent.archived_at.is_(None),
            )
            .with_for_update(read=True)
        )
        agent = await session.scalar(stmt)

        # 1. 判断 Agent 是否存在
        if agent is None:
            raise AgentNotFoundError("Agent 不存在或已归档")

        # 2. 判断 agent.revision 与 data.revision 是否一致
        if agent.revision != data.revision:
            raise AgentRevisionConflictError("Agent 版本冲突，请刷新后重试")

        # 3. 判断 agent.draft_config 是否为 None
        if agent.draft_config is None:
            raise AgentDraftNotConfiguredError("Agent 尚未保存草稿")

        # 4. 创建 ConversationSession ORM 对象
        conversation = ConversationSession(
            agent_id=agent.id,
            agent_revision=agent.revision,
        )
        # 5. 添加到数据库会话
        session.add(conversation)
        # 6. 刷新以获取数据库生成的字段
        await session.flush()
        # 7. 转换为 SessionRead
        result = SessionRead.model_validate(conversation)

    # 8. 事务结束后返回结果
    return result


async def list_sessions(
    session: AsyncSession,
    agent_id: UUID,
    page: int,
    page_size: int,
) -> SessionPage:
    agent = await get_agent(session, agent_id)
    if agent is None:
        raise AgentNotFoundError("Agent 不存在或已归档")

    offset = (page - 1) * page_size

    count_stmt = (
        select(func.count())
        .select_from(ConversationSession)
        .where(ConversationSession.agent_id == agent_id)
    )
    total = await session.scalar(count_stmt) or 0

    stmt = (
        select(ConversationSession)
        .where(ConversationSession.agent_id == agent_id)
        .order_by(
            ConversationSession.created_at.desc(),
            ConversationSession.id.desc(),
        )
        .offset(offset)
        .limit(page_size)
    )
    result = await session.scalars(stmt)
    items = [
        SessionRead.model_validate(item)
        for item in result.all()
    ]

    return SessionPage(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


async def list_turns(
    session: AsyncSession,
    agent_id: UUID,
    session_id: UUID,
    page: int,
    page_size: int,
) -> TurnPage:
    stmt = (
        select(ConversationSession.id)
        .join(
            Agent,
            ConversationSession.agent_id == Agent.id,
        )
        .where(
            ConversationSession.id == session_id,
            ConversationSession.agent_id == agent_id,
            Agent.archived_at.is_(None),
        )
    )

    existing_id = await session.scalar(stmt)
    if existing_id is None:
        raise SessionNotFoundError("会话不存在")

    offset = (page - 1) * page_size
    count_stmt = (
        select(func.count())
        .select_from(Turn)
        .where(Turn.session_id == session_id)
    )
    total = await session.scalar(count_stmt) or 0

    turns_stmt = (
        select(Turn)
        .where(Turn.session_id == session_id)
        .order_by(Turn.turn_no.asc())
        .offset(offset)
        .limit(page_size)
    )
    result = await session.scalars(turns_stmt)
    items = [TurnRead.model_validate(item) for item in result.all()]

    return TurnPage(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )
