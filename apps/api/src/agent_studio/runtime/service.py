from typing import Literal
from uuid import UUID

from sqlalchemy import func, select, update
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
    SessionPage,
    SessionRead,
    TurnCreate,
    TurnPage,
    TurnRead,
)
from agent_studio.runtime.events import append_event_locked


class SessionNotFoundError(Exception):
    pass


class TurnRequestConflictError(Exception):
    pass


class ActiveTurnExistsError(Exception):
    pass


type TurnFinalStatus = Literal[
    "completed",
    "failed",
    "cancelled",
    "timed_out",
    "interrupted",
]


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


async def create_turn(
    session: AsyncSession,
    agent_id: UUID,
    session_id: UUID,
    data: TurnCreate,
) -> tuple[TurnRead, bool]:
    async with session.begin():
        agent_stmt = (
            select(Agent)
            .where(
                Agent.id == agent_id,
                Agent.archived_at.is_(None),
            )
            .with_for_update(read=True)
        )
        agent = await session.scalar(agent_stmt)

        if agent is None:
            raise AgentNotFoundError("Agent 不存在或已归档")

        conversation_stmt = (
            select(ConversationSession)
            .where(
                ConversationSession.id == session_id,
                ConversationSession.agent_id == agent_id,
            )
            .with_for_update()
        )
        conversation = await session.scalar(conversation_stmt)
        if conversation is None:
            raise SessionNotFoundError("会话不存在")

        existing_stmt = (
            select(Turn)
            .where(
                Turn.session_id == session_id,
                Turn.request_id == data.request_id,
            )
        )
        existing_turn = await session.scalar(existing_stmt)
        if existing_turn is not None:
            # 1. 比较已有轮次的问题与本次请求
            if existing_turn.question != data.question:
                # 2. 请求 ID 相同但问题不同，视为幂等冲突
                raise TurnRequestConflictError("请求 ID 已用于不同的问题")

            # 重试直接返回原轮次，即使它还在执行。
            return TurnRead.model_validate(existing_turn), False

        if conversation.agent_revision != agent.revision:
            raise AgentRevisionConflictError("智能体配置已更新，请创建新会话")

        if agent.draft_config is None:
            raise AgentDraftNotConfiguredError("Agent 尚未保存草稿")

        active_stmt = (
            select(Turn.id)
            .where(
                Turn.session_id == session_id,
                Turn.status.in_(["pending", "running"]),
            )
            .limit(1)
        )

        active_turn_id = await session.scalar(active_stmt)
        if active_turn_id is not None:
            raise ActiveTurnExistsError("当前会话已有正在执行的轮次")

        max_turn_stmt = (
            select(func.max(Turn.turn_no))
            .where(Turn.session_id == session_id)
        )

        max_turn_no = await session.scalar(max_turn_stmt)

        next_turn_no = (max_turn_no or 0) + 1

        # 创建 Turn ORM 对象
        turn = Turn(
            session_id=conversation.id,
            turn_no=next_turn_no,
            request_id=data.request_id,
            question=data.question,
        )
        session.add(turn)
        await session.flush()
        result = TurnRead.model_validate(turn)

    return result, True


async def start_turn(
    session: AsyncSession,
    turn_id: UUID,
) -> TurnRead | None:
    async with session.begin():
        stmt = (
            update(Turn)
            .where(
                Turn.id == turn_id,
                Turn.status == "pending",
            )
            .values(
                status="running",
            )
            .returning(Turn)
        )

        turn = await session.scalar(stmt)
        # 如果 turn 为 None，返回 None
        if turn is None:
            return None

        # 2. 使用 TurnRead.model_validate 转换
        result = TurnRead.model_validate(turn)

    # 3. 事务结束后返回转换结果
    return result


async def finish_turn(
    session: AsyncSession,
    turn_id: UUID,
    *,
    status: TurnFinalStatus,
    answer: str | None = None,
    error_code: str | None = None,
) -> TurnRead | None:
    # 1. 只允许定义的 Turn 终态
    if status not in (
        "completed",
        "failed",
        "cancelled",
        "timed_out",
        "interrupted",
    ):
        raise ValueError("非法的 Turn 终态")

    # 2. completed 必须包含非空白回答
    if status == "completed" and (answer is None or not answer.strip()):
        raise ValueError("completed 状态必须提供非空白回答")

    # 3. completed 不允许携带 error_code
    if status == "completed" and error_code is not None:
        raise ValueError("completed 状态不能携带 error_code")

    # 4. 非 completed 状态不允许携带 answer
    if status != "completed" and answer is not None:
        raise ValueError("非 completed 状态不能携带 answer")

    # 5. failed、timed_out、interrupted 必须提供非空白 error_code
    if status in ("failed", "timed_out", "interrupted") and (
        error_code is None or not error_code.strip()
    ):
        raise ValueError(f"{status} 状态必须提供非空白 error_code")

    allowed_statuses = (
        ("pending", "running")
        if status in ("cancelled", "interrupted")
        else ("running",)
    )

    async with session.begin():
        stmt = (
            update(Turn)
            .where(
                Turn.id == turn_id,
                Turn.status.in_(allowed_statuses),
            )
            .values(
                status=status,
                answer=answer,
                error_code=error_code,
                finished_at=func.now(),
            )
            .returning(Turn)
        )

        turn = await session.scalar(stmt)
        if turn is None:
            return None

        # 写入 terminal 事件
        await append_event_locked(
            session,
            turn_id=turn.id,
            event_type="terminal",
            payload={
                "status": status,
                "error_code": error_code,
            },
        )

        result = TurnRead.model_validate(turn)

    return result
