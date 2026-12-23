from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.runtime.models import Turn
from agent_studio.runtime.schemas import TurnRead


async def load_history(
    session: AsyncSession,
    *,
    turn: TurnRead,
    context_rounds: int,
) -> list[dict[str, str]]:
    if context_rounds < 1:
        raise ValueError("context_rounds 必须大于或等于 1")

    if context_rounds == 1:
        return []

    stmt = (
        select(
            Turn.question,
            Turn.answer,
        )
        .where(
            Turn.session_id == turn.session_id,  # 1. 同一个 Session
            Turn.turn_no < turn.turn_no,  # 2. 轮次编号小于当前轮
            Turn.status == "completed",  # 3. 状态为 completed
            Turn.answer.is_not(None),  # 4. 回答不为空
        )
        .order_by(Turn.turn_no.desc())  # 按轮次编号降序
        .limit(context_rounds - 1)  # 历史轮数
    )
    async with session.begin():
        result = await session.execute(stmt)
        rows = result.all()

    messages: list[dict[str, str]] = []
    for question, answer in reversed(rows):
        messages.append({"role": "user", "content": question})
        messages.append({"role": "assistant", "content": answer})

    return messages
