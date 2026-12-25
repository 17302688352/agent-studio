import asyncio
import json
import logging
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx2
import pytest

from agent_studio import tools
from agent_studio.runtime.harness import ExecutionLimits, RunBudget
from agent_studio.runtime.loop import execute_single_tool
from agent_studio.runtime.middleware import ToolContext, run_chain
from agent_studio.runtime.tool_middleware import build_tool_audit, build_tool_policy, logger
from agent_studio.tools.calls import ToolCall

pytestmark = pytest.mark.anyio
NPM = "get_npm_latest"


@pytest.mark.parametrize("fail", [False, True])
async def test_chain_unwinds_in_reverse_order(fail):
    trace = []

    def layer(name):
        async def middleware(context, next_call):
            trace.append(f"+{name}")
            try:
                return await next_call()
            finally:
                trace.append(f"-{name}")

        return middleware

    async def handler():
        trace.append("handler")
        if fail:
            raise ValueError("upstream")
        return 42

    chain = run_chain(None, [layer("A"), layer("B")], handler)
    if fail:
        with pytest.raises(ValueError, match="upstream"):
            await chain
    else:
        assert await chain == 42
    assert trace == ["+A", "+B", "handler", "-B", "-A"]


# 两个并发的 next_call 只能触发一次下游副作用。
async def test_next_call_can_only_enter_once():
    async def duplicate(context, next_call):
        return await asyncio.gather(next_call(), next_call(), return_exceptions=True)

    handler = AsyncMock(return_value=42)
    first, second = await run_chain(None, [duplicate], handler)
    assert first == 42
    assert isinstance(second, RuntimeError)
    handler.assert_awaited_once()


@pytest.fixture
def audit_rows(caplog):
    caplog.set_level(logging.INFO, logger=logger.name)

    def read():
        records = [r.getMessage() for r in caplog.records if r.name == logger.name]
        assert all("private-marker" not in record for record in records)
        return [json.loads(record) for record in records]

    return read


# 拒绝必须发生在申请许可之前，即使所有许可已被其他工具占用。
async def test_denied_call_skips_dispatch_and_redacts_metadata(audit_rows):
    agent_id, turn_id = uuid4(), uuid4()
    budget = RunBudget(ExecutionLimits(tool_concurrency=1), started_at=asyncio.get_running_loop().time())
    allowed = frozenset({NPM})
    registry = tools.build_tool_registry(allowed)
    assert [item["function"]["name"] for item in registry.definitions()] == [NPM]
    assert tools.build_tool_registry(frozenset()).definitions() == []
    steps = []

    async def record(step):
        steps.append(step)

    async with asyncio.timeout(2), budget.tool_slots:
        result = await execute_single_tool(
            call=ToolCall("private-marker", "private-marker", "private-marker"),
            index=0, iteration=2, registry=registry, budget=budget, on_step=record,
            tool_middlewares=(
                build_tool_audit(agent_id=agent_id, turn_id=turn_id),
                build_tool_policy(allowed),
            ),
        )
    assert result["error"]["code"] == "TOOL_FORBIDDEN"
    assert [step.name for step in steps] == ["unknown", "unknown"]
    assert steps[-1].error_code == "TOOL_FORBIDDEN"
    row, = audit_rows()
    assert row["duration_ms"] >= 0
    assert row == {
        "event": "tool.finished", "tool": "unknown", "agent_id": str(agent_id),
        "turn_id": str(turn_id), "iteration": 2, "outcome": "denied",
        "duration_ms": row["duration_ms"],
    }


# 让真实注册表处理一次临时失败，审计包住整个重试过程。
async def test_retry_produces_one_logical_audit(monkeypatch, audit_rows):
    lookup = AsyncMock(side_effect=[httpx2.ReadTimeout("private-marker"), {"value": "private-marker"}])
    monkeypatch.setattr(tools, "get_npm_latest", lookup)
    budget = RunBudget(ExecutionLimits(tool_retries=1), started_at=asyncio.get_running_loop().time())
    result = await execute_single_tool(
        call=ToolCall("private-marker", NPM, '{"package":"vue"}'),
        index=0, iteration=1, registry=tools.build_tool_registry(), budget=budget,
        tool_middlewares=(build_tool_audit(agent_id=uuid4(), turn_id=uuid4()),),
    )
    assert lookup.await_count == 2 and result["ok"]
    assert [row["outcome"] for row in audit_rows()] == ["success"]


# 同一个中间件实例同时处理多次调用，每次都应独立收尾并传播原异常。
async def test_parallel_audits_keep_outcomes_isolated(audit_rows):
    audit = build_tool_audit(agent_id=uuid4(), turn_id=uuid4())
    entered = asyncio.Event()

    async def wait():
        entered.set()
        await asyncio.Event().wait()

    async def fail():
        raise ValueError("private-marker")

    async with asyncio.timeout(2), asyncio.TaskGroup() as group:
        task = group.create_task(run_chain(ToolContext("a", NPM, 1), [audit], wait))
        await entered.wait()
        with pytest.raises(ValueError, match="private-marker"):
            await run_chain(ToolContext("b", NPM, 2), [audit], fail)
        task.cancel()
    assert task.cancelled()
    assert [(row["iteration"], row["outcome"]) for row in audit_rows()] == [
        (2, "exception"), (1, "cancelled"),
    ]
