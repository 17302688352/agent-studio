import asyncio
import json
from contextlib import aclosing
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx2
import pytest

from agent_studio import tools
from agent_studio.chat import ReplyDelta, ReplyDone, TokenUsage, stream_reply
from agent_studio.config import ArkSettings
from agent_studio.exceptions import (
    ModelConfigError,
    ModelInvalidResponseError,
    ModelRateLimitError,
    ModelTimeoutError,
    ModelUnavailableError,
    ModelUpstreamError,
)
from agent_studio.runtime.harness import ExecutionLimits, RunBudget
from agent_studio.runtime.loop import run_agent_loop
from agent_studio.runtime.tool_middleware import build_tool_audit, build_tool_policy

pytestmark = pytest.mark.anyio


def chunk(content=None, *, finish=None, usage=None, **delta) -> bytes:
    if content is not None:
        delta["content"] = content
    choice = {"index": 0, "delta": delta, "finish_reason": finish}
    data = {
        "object": "chat.completion.chunk",
        "model": "returned-model",
        "choices": [] if usage is not None else [choice],
        "usage": usage,
    }
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


class Body(httpx2.AsyncByteStream):
    """按需投递字节或抛出网络错误，记录是否提前读完或关闭。"""

    def __init__(self, *parts: bytes | Exception):
        self.parts = parts
        self.read_count = 0
        self.closed = False

    async def __aiter__(self):
        for part in self.parts:
            self.read_count += 1
            if isinstance(part, Exception):
                raise part
            yield part

    async def aclose(self):
        self.closed = True


def supply(upstream: AsyncMock, *parts: bytes | Exception) -> Body:
    body = Body(*parts)
    upstream.return_value = httpx2.Response(
        200, headers={"Content-Type": "text/event-stream"}, stream=body
    )
    return body


async def test_incremental_delivery_and_trailing_usage(upstream: AsyncMock):
    usage = {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}
    body = supply(
        upstream,
        chunk(role="assistant", reasoning_content="private"),
        chunk("你"),
        chunk(" \n"),
        chunk("好"),
        chunk(finish="stop"),
        chunk(usage=usage),
        b"data: [DONE]\n\n",
    )
    async with aclosing(stream_reply("问候")) as events:
        upstream.assert_not_called()
        assert await anext(events) == ReplyDelta(content="你")
        assert body.read_count == 2
        assert [event async for event in events] == [
            ReplyDelta(content=" \n"),
            ReplyDelta(content="好"),
            ReplyDone(model="returned-model", finish_reason="stop", usage=TokenUsage(**usage)),
        ]
    assert body.closed
    upstream.assert_awaited_once()
    payload = json.loads(upstream.await_args.args[0].content)
    assert payload["stream"] is True
    assert payload["stream_options"]["include_usage"] is True
    assert payload["messages"][-1] == {"role": "user", "content": "问候"}


# 保留 SDK 的流解析和第二次请求构造，只替换外部模型响应与 npm 网络调用。
async def test_loop_returns_mixed_tool_results_in_order(upstream, monkeypatch):
    allowed = frozenset({"get_npm_latest"})
    lookup = AsyncMock(return_value={"version": "3.5.0"})
    monkeypatch.setattr(tools, "get_npm_latest", lookup)
    calls = [
        {"index": 0, "id": "a", "function": {"name": "get_npm_latest", "arguments": '{"package":'}},
        {"index": 1, "id": "b", "function": {"name": "get_github_release", "arguments": "{}"}},
    ]

    def response(*parts, prompt, completion):
        usage = dict(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion)
        return httpx2.Response(
            200, headers={"Content-Type": "text/event-stream"},
            stream=Body(*parts, chunk(usage=usage), b"data: [DONE]\n\n"),
        )

    upstream.side_effect = [
        response(
            chunk(tool_calls=calls),
            chunk(tool_calls=[{"index": 0, "function": {"arguments": '"vue"}'}}]),
            chunk(finish="tool_calls"), prompt=10, completion=4,
        ),
        response(chunk("已查询", finish="stop"), prompt=25, completion=3),
    ]
    budget = RunBudget(ExecutionLimits(max_iterations=2), started_at=asyncio.get_running_loop().time())
    events = run_agent_loop(
        "查询 Vue", registry=tools.build_tool_registry(allowed), model_id="test-model",
        system_prompt="test", max_tokens=128, budget=budget,
        tool_middlewares=(build_tool_audit(agent_id=uuid4(), turn_id=uuid4()), build_tool_policy(allowed)),
    )
    delta, done = [event async for event in events]
    assert delta.content == "已查询"
    assert done.usage == TokenUsage(prompt_tokens=35, completion_tokens=7, total_tokens=42)
    assert budget.used_iterations == upstream.await_count == 2
    lookup.assert_awaited_once()
    assert lookup.await_args.args[0].package == "vue"
    payload = json.loads(upstream.await_args.args[0].content)
    assert [tool["function"]["name"] for tool in payload["tools"]] == ["get_npm_latest"]
    assistant, npm, denied = payload["messages"][-3:]
    assert [item["id"] for item in assistant["tool_calls"]] == ["a", "b"]
    assert [npm["tool_call_id"], denied["tool_call_id"]] == ["a", "b"]
    assert json.loads(npm["content"])["data"]["version"] == "3.5.0"
    assert json.loads(denied["content"])["error"]["code"] == "TOOL_FORBIDDEN"


async def test_length_and_no_usage(upstream: AsyncMock):
    supply(upstream, chunk("部分", finish="length"), b"data: [DONE]\n\n")
    assert [event async for event in stream_reply("问候")] == [
        ReplyDelta(content="部分"),
        ReplyDone(model="returned-model", finish_reason="length", usage=None),
    ]


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        ((chunk(" \t", finish="stop"),), ModelInvalidResponseError),
        ((chunk("半句"),), ModelInvalidResponseError),
        ((chunk("好", finish="stop"), chunk(usage={"total_tokens": -1})), ModelInvalidResponseError),
        ((chunk("半句"), httpx2.ReadTimeout("timeout")), ModelTimeoutError),
        ((chunk("半句"), httpx2.ReadError("disconnect")), ModelUnavailableError),
        ((chunk("半句"), b'data: {"error":{"message":"private"}}\n\n'), ModelUpstreamError),
        ((chunk("半句"), b"data: {invalid}\n\n"), ModelInvalidResponseError),
    ],
    ids=["blank", "no-finish", "bad-usage", "timeout", "disconnect", "error-event", "bad-json"],
)
async def test_failure_never_emits_done(upstream: AsyncMock, parts, expected):
    body = supply(upstream, *parts)
    with pytest.raises(expected) as caught:
        async for event in stream_reply("问候"):
            assert isinstance(event, ReplyDelta)
    assert "private" not in str(caught.value)
    assert body.closed
    upstream.assert_awaited_once()


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, ModelConfigError), (429, ModelRateLimitError), (503, ModelUnavailableError)],
)
async def test_error_before_first_event(upstream: AsyncMock, status, expected):
    upstream.return_value = httpx2.Response(status, json={"error": {"message": "private"}})
    with pytest.raises(expected):
        await anext(stream_reply("问候"))
    upstream.assert_awaited_once()


async def test_closing_consumer_stops_reading(upstream: AsyncMock):
    body = supply(upstream, chunk("首段"), chunk("下一段"))
    async with aclosing(stream_reply("问候")) as events:
        assert await anext(events) == ReplyDelta(content="首段")
    assert body.closed
    assert body.read_count == 1


async def test_slow_consumer_is_not_cancelled(upstream: AsyncMock, settings: ArkSettings):
    settings.timeout_seconds = 0.1
    body = supply(upstream, chunk("首段"), chunk("下一段"))

    async def consume():
        async with aclosing(stream_reply("问候")) as events:
            assert await anext(events) == ReplyDelta(content="首段")
            await asyncio.sleep(0.2)
            # 消费者不会被打断，恢复取值时仍遵守原始截止时间。
            with pytest.raises(ModelTimeoutError):
                await anext(events)

    task = asyncio.create_task(consume())
    await asyncio.wait({task})
    assert not task.cancelled()
    task.result()
    assert body.closed
    assert body.read_count == 1


@pytest.mark.parametrize("cancel", [False, True], ids=["deadline", "cancel"])
async def test_pending_read_releases_stream(
    upstream: AsyncMock, settings: ArkSettings, cancel: bool
):
    started = asyncio.Event()
    settings.timeout_seconds = 3 if cancel else 0.1

    class WaitingBody(Body):
        async def __aiter__(self):
            yield chunk("首段")
            started.set()
            await asyncio.sleep(2)
            yield chunk(finish="stop")

    body = WaitingBody()
    upstream.return_value = httpx2.Response(
        200, headers={"Content-Type": "text/event-stream"}, stream=body
    )
    async with aclosing(stream_reply("问候")) as events:
        assert await anext(events) == ReplyDelta(content="首段")
        pending = asyncio.create_task(anext(events))
        await asyncio.wait_for(started.wait(), timeout=1)
        if cancel:
            pending.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else ModelTimeoutError):
            await pending
    assert body.closed
