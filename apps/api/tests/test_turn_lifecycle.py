import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_studio.runtime import streaming, tasks
from agent_studio.runtime.models import TurnEvent

pytestmark = pytest.mark.anyio


# 关停必须覆盖尚未进入协程的任务。无绑定的 Session 不连接数据库。
@pytest.mark.parametrize("started", [False, True])
async def test_shutdown_interrupts_each_turn_once(monkeypatch, started):
    entered, released = asyncio.Event(), asyncio.Event()
    agent_id, turn_id = uuid4(), uuid4()

    async def execute(*args, **kwargs):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            released.set()

    runner = AsyncMock(side_effect=execute)
    finish = AsyncMock()
    monkeypatch.setattr(tasks, "execute_turn", runner)
    monkeypatch.setattr(tasks, "finish_turn", finish)
    manager = tasks.TurnTaskManager(async_sessionmaker())
    async with asyncio.timeout(2):
        manager.submit(agent_id=agent_id, turn_id=turn_id)
        manager.submit(agent_id=agent_id, turn_id=turn_id)
        if started:
            await entered.wait()
        await manager.shutdown()
        await manager.shutdown()
    assert runner.call_count == 1
    assert entered.is_set() == released.is_set() == started
    assert not manager._tasks
    finish.assert_awaited_once()
    assert finish.await_args.args[1] == turn_id
    assert finish.await_args.kwargs == {"status": "interrupted", "error_code": "SERVER_SHUTDOWN"}


# 即使数据库已是终态，仍要读完剩余批次，再结束订阅。
async def test_replay_advances_cursor_until_terminal(monkeypatch):
    turn_id = uuid4()
    delta = TurnEvent(turn_id=turn_id, sequence=2, event_type="delta", payload={"content": "好"})
    end = TurnEvent(
        turn_id=turn_id, sequence=3, event_type="terminal",
        payload={"status": "interrupted", "error_code": "SERVER_RESTARTED"},
    )
    read = AsyncMock(side_effect=[("interrupted", [delta]), ("interrupted", [end]), ("interrupted", [])])
    monkeypatch.setattr(streaming, "read_event_batch", read)

    async def replay(after):
        events = streaming.stream_turn_events(async_sessionmaker(), turn_id=turn_id, after=after)
        return [frame async for frame in events]

    assert await replay(1) == [
        'id: 2\nevent: delta\ndata: {"content":"好"}\n\n',
        'id: 3\nevent: terminal\ndata: {"status":"interrupted","error_code":"SERVER_RESTARTED"}\n\n',
    ]
    assert await replay(3) == []
    assert [call.kwargs["after"] for call in read.await_args_list] == [1, 2, 3]
