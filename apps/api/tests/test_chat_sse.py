import asyncio
import json
from contextlib import aclosing
from unittest.mock import AsyncMock, patch

import httpx2
import pytest
from fastapi.testclient import TestClient

from agent_studio.chat import ReplyDelta, ReplyDone
from agent_studio.main import app, encode_sse, stream_sse

PATH = "/api/chat/stream"


def test_delta_escapes_newlines_and_preserves_text():
    text = '  你好 🌍\r\n\r\nevent: done\ndata: "引号" \\ '
    frame = encode_sse(ReplyDelta(content=text))
    event, data, *end = frame.split("\n")
    assert event == "event: delta"
    assert data.startswith("data: ")
    assert json.loads(data[6:]) == {"content": text}
    assert end == ["", ""]


def test_done_keeps_null_usage_and_finish_reason():
    frame = encode_sse(ReplyDone(model="test-model", finish_reason="length"))
    assert frame.startswith("event: done\ndata: ") and frame.endswith("\n\n")
    assert json.loads(frame.split("data: ", 1)[1]) == {
        "model": "test-model",
        "finish_reason": "length",
        "usage": None,
    }


@pytest.mark.parametrize(
    "payload",
    [{}, {"question": None}, {"question": " \n "}, {"question": "a" * 2001}],
    ids=["missing", "null", "blank", "too-long"],
)
def test_invalid_question_returns_json_before_streaming(payload, upstream: AsyncMock):
    with TestClient(app) as client:
        response = client.post(PATH, json=payload)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["detail"][0]["loc"] == ["body", "question"]
    upstream.assert_not_called()


def test_stream_openapi():
    operation = app.openapi()["paths"][PATH]["post"]
    body = operation["requestBody"]["content"]["application/json"]
    assert body["schema"]["$ref"] == "#/components/schemas/ChatRequest"
    responses = operation["responses"]
    assert set(responses["200"]["content"]) == {"text/event-stream"}
    assert responses["200"]["content"]["text/event-stream"]["schema"]["type"] == "string"
    assert "application/json" in responses["422"]["content"]


@pytest.mark.anyio
async def test_closing_sse_closes_business_generator():
    closed = False

    async def replies(question):
        nonlocal closed
        try:
            yield ReplyDelta(content=question)
            pytest.fail("消费方停止后不应继续拉取")
        finally:
            closed = True

    with patch("agent_studio.main.stream_reply", replies):
        async with aclosing(stream_sse("首段")) as stream:
            assert "首段" in await anext(stream)
        assert closed


@pytest.mark.anyio
async def test_asgi_sends_first_delta_before_upstream_finishes(upstream: AsyncMock):
    # 在 ASGI 发送边界观察时序，避免只检查拼接后的完整响应。
    first_sent = asyncio.Event()
    usage = {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}

    def part(choices: list, usage=None) -> bytes:
        data = {"model": "offline-model", "choices": choices, "usage": usage}
        return f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode()

    class GatedBody(httpx2.AsyncByteStream):
        async def __aiter__(self):
            yield part([{"delta": {"content": "你", "reasoning_content": "private"}}])
            await asyncio.wait_for(first_sent.wait(), timeout=2)
            yield part([{"delta": {"content": "好"}, "finish_reason": "stop"}])
            yield part([], usage)
            yield b"data: [DONE]\n\n"

    upstream.return_value = httpx2.Response(
        200, headers={"content-type": "text/event-stream"}, stream=GatedBody()
    )
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": PATH,
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    messages = []

    async def receive():
        return {"type": "http.request", "body": json.dumps({"question": "  问候  "}).encode()}

    async def send(message):
        messages.append(message)
        if message.get("body") and not first_sent.is_set():
            assert message["more_body"] is True
            assert message["body"].decode() == 'event: delta\ndata: {"content":"你"}\n\n'
            first_sent.set()

    await app(scope, receive, send)
    upstream.assert_awaited_once()
    payload = json.loads(upstream.await_args.args[0].content)
    assert payload["messages"][-1]["content"] == "问候"
    start, *body = messages
    assert start["type"] == "http.response.start" and start["status"] == 200
    headers = dict(start["headers"])
    assert headers[b"content-type"].startswith(b"text/event-stream")
    assert headers[b"cache-control"] == b"no-cache"
    assert headers[b"x-accel-buffering"] == b"no"
    assert not body[-1].get("more_body", False)
    text = b"".join(message["body"] for message in body).decode()
    frames = text.split("\n\n")
    assert frames[:2] == [
        'event: delta\ndata: {"content":"你"}',
        'event: delta\ndata: {"content":"好"}',
    ]
    assert frames[3:] == [""]
    name, data = frames[2].split("\n")
    assert name == "event: done"
    assert json.loads(data.removeprefix("data: ")) == {
        "model": "offline-model",
        "finish_reason": "stop",
        "usage": usage,
    }
