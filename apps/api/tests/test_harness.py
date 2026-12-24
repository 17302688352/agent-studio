import asyncio
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents import debug
from agent_studio.agents.models import Agent
from agent_studio.agents.service import AgentRevisionConflictError
from agent_studio.chat import ToolCallsReady
from agent_studio.models.schemas import ModelOption
from agent_studio.runtime import loop
from agent_studio.runtime.harness import (
    AgentTimeoutError,
    ExecutionLimits,
    IterationLimitError,
    RunBudget,
)
from agent_studio.tools.calls import ToolCall
from agent_studio.tools.dependencies import NpmLatestArgs
from agent_studio.tools.registry import ToolRegistry, ToolSpec

pytestmark = pytest.mark.anyio


# 只替换数据库读操作和模型目录，保留草稿解析与修订校验。
async def test_snapshot_stays_on_its_revision(monkeypatch):
    agent = Agent(
        id=uuid4(), revision=1,
        draft_config=dict(model_key="local", system_prompt="first", max_tokens=128),
    )
    session = MagicMock(spec=AsyncSession)
    session.scalar.return_value = agent
    monkeypatch.setattr(debug, "get_model_option", lambda key: ModelOption(key=key, name=key))

    first = await debug.prepare_debug_snapshot(session, agent.id, 1)
    assert first.limits == ExecutionLimits()
    assert "limits" not in agent.draft_config
    agent.revision = 2
    agent.draft_config.update(system_prompt="second", limits={"tool_retries": 0})
    with pytest.raises(AgentRevisionConflictError):
        await debug.prepare_debug_snapshot(session, agent.id, 1)
    second = await debug.prepare_debug_snapshot(session, agent.id, 2)
    assert (first.system_prompt, first.limits.tool_retries) == ("first", 1)
    assert (second.system_prompt, second.limits.tool_retries) == ("second", 0)
    with pytest.raises(ValidationError):
        second.limits.tool_retries = 1


async def test_shared_deadline_and_independent_turns():
    now = asyncio.get_running_loop().time()
    limits = ExecutionLimits(agent_timeout_seconds=30, tool_timeout_seconds=20)
    running = RunBudget(limits, started_at=now - 20)
    assert running.tool_deadline() == running.deadline == now + 10
    assert running.take_decision() == 1

    expired = RunBudget(limits, started_at=now - 31)
    with pytest.raises(AgentTimeoutError):
        expired.take_decision()
    assert expired.used_iterations == 0
    assert RunBudget(limits, started_at=now).take_decision() == 1


# 最后一次决策若要求工具，不应启动无法回填给模型的调用。
async def test_last_decision_does_not_dispatch_tools(monkeypatch):
    registry = ToolRegistry()
    called = []

    async def lookup(args):
        called.append(args.package)
        return {}

    async def decide(*args, **kwargs):
        call = ToolCall("c1", "lookup", '{"package":"vue"}')
        yield ToolCallsReady(model="local", calls=[call])

    registry.register(ToolSpec("lookup", "lookup", NpmLatestArgs, lookup))
    monkeypatch.setattr(loop, "stream_decision", decide)
    budget = RunBudget(ExecutionLimits(max_iterations=1), started_at=asyncio.get_running_loop().time())
    events = loop.run_agent_loop(
        "version", registry=registry, model_id="local", system_prompt="test",
        max_tokens=128, budget=budget,
    )
    with pytest.raises(IterationLimitError):
        await anext(events)
    assert budget.used_iterations == 1
    assert called == []


# 用事件等到工具真正占用许可，再取消，避免依赖固定的睡眠时间。
async def test_cancel_releases_tool_slot():
    started = asyncio.Event()
    registry = ToolRegistry()

    async def wait_for_cancel(args):
        started.set()
        await asyncio.Event().wait()

    registry.register(ToolSpec("lookup", "lookup", NpmLatestArgs, wait_for_cancel, read_only=True))
    budget = RunBudget(ExecutionLimits(tool_concurrency=1), started_at=asyncio.get_running_loop().time())
    async with asyncio.timeout(2), asyncio.TaskGroup() as group:
        task = group.create_task(loop.execute_tool_with_retry(
            registry, name="lookup", arguments='{"package":"vue"}', budget=budget,
        ))
        await started.wait()
        assert budget.tool_slots.locked()
        task.cancel()
    assert task.cancelled()
    assert not budget.tool_slots.locked()
