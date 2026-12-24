import asyncio
import logging
from contextlib import aclosing
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
)

from agent_studio.agents.debug import prepare_debug_snapshot
from agent_studio.agents.service import AgentRevisionConflictError
from agent_studio.chat import ReplyDelta, ReplyDone, stream_reply
from agent_studio.config import RuntimeSettings
from agent_studio.exceptions import ModelError, ModelTimeoutError
from agent_studio.runtime.context import load_history
from agent_studio.runtime.events import append_delta, append_progress
from agent_studio.runtime.harness import IterationLimitError
from agent_studio.runtime.loop import run_agent_loop
from agent_studio.runtime.models import ConversationSession
from agent_studio.runtime.schemas import RunStep
from agent_studio.runtime.service import finish_turn, start_turn
from agent_studio.tools import build_tool_registry

logger = logging.getLogger(__name__)


# 先领取执行权。模型和工具运行期间不持有数据库事务，按事件短事务落库。
async def execute_turn(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    agent_id: UUID,
    turn_id: UUID,
) -> None:
    async with session_factory() as session:
        turn = await start_turn(session, turn_id)

        if turn is None:
            return

        try:
            async with session.begin():
                stmt = (
                    select(ConversationSession.agent_revision)
                    .where(
                        ConversationSession.id == turn.session_id,
                        ConversationSession.agent_id == agent_id,
                    )
                )
                revision = await session.scalar(stmt)

            if revision is None:
                await finish_turn(
                    session,
                    turn.id,
                    status="failed",
                    error_code="SESSION_NOT_FOUND",
                )
                return

            snapshot = await prepare_debug_snapshot(
                session,
                agent_id,
                revision,
            )
            history = await load_history(
                session,
                turn=turn,
                context_rounds=6,
            )
            parts: list[str] = []

            # 前置正文可在流中短暂展示，确认是工具决策后从最终回答中移除。
            async def record_step(step: RunStep) -> None:
                saved = await append_progress(
                    session, turn_id=turn.id, event_type="step",
                    payload=step.model_dump(mode="json", exclude_none=True),
                )
                if saved is None:
                    raise asyncio.CancelledError()
                if step.state in ("tools", "limit"):
                    parts.clear()

            if str(agent_id) == RuntimeSettings().tool_agent_id:
                events = run_agent_loop(
                    turn.question,
                    registry=build_tool_registry(),
                    model_id=snapshot.model_id,
                    system_prompt=snapshot.system_prompt,
                    max_tokens=snapshot.max_tokens,
                    history=history,
                    max_iterations=5,
                    on_step=record_step,
                )
            else:
                events = stream_reply(
                    turn.question,
                    model_id=snapshot.model_id,
                    system_prompt=snapshot.system_prompt,
                    max_tokens=snapshot.max_tokens,
                    history=history,
                )

            async with aclosing(events):
                async for event in events:
                    if isinstance(event, ReplyDelta):
                        saved_event = await append_delta(
                            session,
                            turn_id=turn.id,
                            content=event.content,
                        )
                        if saved_event is None:
                            return
                        parts.append(event.content)
                    elif isinstance(event, ReplyDone):
                        answer = "".join(parts)
                        await finish_turn(
                            session,
                            turn.id,
                            status="completed",
                            answer=answer,
                            reply=event,
                        )
                        return
        except asyncio.CancelledError:
            raise
        except ModelTimeoutError as exc:
            await finish_turn(
                session,
                turn.id,
                status="timed_out",
                error_code=exc.code,
            )
        except ModelError as exc:
            await finish_turn(
                session,
                turn.id,
                status="failed",
                error_code=exc.code,
            )
        except AgentRevisionConflictError:
            await finish_turn(
                session,
                turn.id,
                status="failed",
                error_code="AGENT_REVISION_CONFLICT",
            )
        except IterationLimitError as exc:
            await finish_turn(
                session,
                turn.id,
                status="failed",
                error_code=exc.code,
            )
        except Exception:
            logger.exception("Turn execution failed")
            await finish_turn(
                session,
                turn.id,
                status="failed",
                error_code="INTERNAL_ERROR",
            )
