import asyncio
import json

from collections.abc import AsyncGenerator
from uuid import UUID

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
)

from agent_studio.runtime.events import read_event_batch
from agent_studio.runtime.models import TurnEvent


def encode_turn_event(event: TurnEvent) -> str:
    if event.event_type not in {"delta", "step", "terminal"}:
        return ""

    data = json.dumps(
        event.payload,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return (
        f"id: {event.sequence}\n"
        f"event: {event.event_type}\n"
        f"data: {data}\n\n"
    )


async def stream_turn_events(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    turn_id: UUID,
    after: int,
) -> AsyncGenerator[str, None]:
    cursor = after
    terminal_statuses = {"completed", "failed", "cancelled", "timed_out", "interrupted"}

    while True:
        async with session_factory() as session:
            turn_status, events = await read_event_batch(
                session,
                turn_id=turn_id,
                after=cursor,
            )

        for event in events:
            encoded = encode_turn_event(event)
            cursor = event.sequence
            if encoded:
                yield encoded
            if event.event_type == "terminal":
                return

        if not events and turn_status in terminal_statuses:
            return

        if not events:
            await asyncio.sleep(0.1)
