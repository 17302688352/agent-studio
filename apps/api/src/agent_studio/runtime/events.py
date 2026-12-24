from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.runtime.models import Turn, TurnEvent


async def append_event_locked(
    session: AsyncSession,
    *,
    turn_id: UUID,
    event_type: str,
    payload: dict[str, Any],
) -> TurnEvent:
    # 1. 查询当前 Turn 最大的 sequence
    max_sequence_stmt = (
        select(func.max(TurnEvent.sequence))
        .where(TurnEvent.turn_id == turn_id)
    )
    max_sequence = await session.scalar(max_sequence_stmt)

    # 2. 计算下一个 sequence，从 1 开始
    next_sequence = (max_sequence or 0) + 1

    # 3. 创建 TurnEvent 对象
    event = TurnEvent(
        turn_id=turn_id,
        sequence=next_sequence,
        event_type=event_type,
        payload=payload,
    )

    # 4. 添加到数据库会话
    session.add(event)

    # 5. 刷新以执行 INSERT
    await session.flush()

    # 6. 返回事件对象
    return event


async def append_delta(
    session: AsyncSession,
    *,
    turn_id: UUID,
    content: str,
) -> TurnEvent | None:
    return await append_progress(
        session, turn_id=turn_id, event_type="delta", payload={"content": content}
    )


# 步骤与正文共用同一把行锁和序号，取消或写入终态后停止追加。
async def append_progress(
    session: AsyncSession,
    *,
    turn_id: UUID,
    event_type: Literal["delta", "step"],
    payload: dict[str, Any],
) -> TurnEvent | None:
    async with session.begin():
        # 1–3. 查询并锁定处于 running 状态的 Turn
        stmt = (
            select(Turn)
            .where(
                Turn.id == turn_id,
                Turn.status == "running",
            )
            .with_for_update()
        )
        turn = await session.scalar(stmt)

        # 4. 没有符合条件的记录时返回 None
        if turn is None:
            return None

        return await append_event_locked(
            session,
            turn_id=turn_id,
            event_type=event_type,
            payload=payload,
        )


async def read_event_batch(
    session: AsyncSession,
    *,
    turn_id: UUID,
    after: int,
    limit: int = 100,
) -> tuple[str, list[TurnEvent]]:

    async with session.begin():
        # 先读状态，避免空批次与随后提交的终态组合导致漏发最后一帧。
        status = await session.scalar(select(Turn.status).where(Turn.id == turn_id))
        if status is None:
            raise ValueError("Turn 不存在")

        stmt = (
            select(TurnEvent)
            .where(
                TurnEvent.turn_id == turn_id,
                TurnEvent.sequence > after,
            )
            .order_by(TurnEvent.sequence.asc())
            .limit(limit)
        )
        result = await session.scalars(stmt)
        events = list(result)

    return status, events
