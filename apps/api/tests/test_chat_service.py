import asyncio
import json
from unittest.mock import AsyncMock

import httpx2
import openai
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from agent_studio import chat
from agent_studio.config import ArkSettings
from agent_studio.exceptions import (
    ModelConfigError,
    ModelError,
    ModelInvalidResponseError,
    ModelRateLimitError,
    ModelTimeoutError,
    ModelUnavailableError,
    ModelUpstreamError,
)
from agent_studio.main import app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> ArkSettings:
    config = ArkSettings(
        _env_file=None, api_key="offline-test-key", model_id="test-model", timeout_seconds=3
    )
    monkeypatch.setattr(chat, "ArkSettings", lambda: config)
    return config


@pytest.fixture
def upstream(monkeypatch: pytest.MonkeyPatch, settings: ArkSettings) -> AsyncMock:
    # 保留 SDK 的请求构造、响应解析和异常转换，仅替换 HTTP 传输层。
    send = AsyncMock()

    def offline_client(**kwargs) -> openai.AsyncOpenAI:
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(send))
        return openai.AsyncOpenAI(http_client=http, **kwargs)

    monkeypatch.setattr(chat, "AsyncOpenAI", offline_client)
    return send


def completion(**overrides) -> httpx2.Response:
    body = {
        "id": "test-completion",
        "object": "chat.completion",
        "created": 1,
        "model": "returned-model",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "你好", "reasoning_content": "private"},
            }
        ],
        **overrides,
    }
    return httpx2.Response(200, json=body)


@pytest.mark.anyio
@pytest.mark.parametrize("with_usage", [True, False])
async def test_generate_reply_maps_public_fields(upstream: AsyncMock, with_usage: bool) -> None:
    usage = {"prompt_tokens": 59, "completion_tokens": 65, "total_tokens": 124}
    upstream.return_value = completion(usage=usage) if with_usage else completion()
    reply = await chat.generate_reply("你好")

    assert reply.model_dump() == {
        "answer": "你好",
        "model": "returned-model",
        "finish_reason": "stop",
        "usage": usage if with_usage else None,
    }
    upstream.assert_awaited_once()
    request = upstream.await_args.args[0]
    assert request.method == "POST"
    assert request.url.path.endswith("/chat/completions")
    body = json.loads(request.content)
    assert body["model"] == "test-model"
    assert body["stream"] is False
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][1] == {"role": "user", "content": "你好"}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (400, ModelUpstreamError),
        (401, ModelConfigError),
        (403, ModelConfigError),
        (429, ModelRateLimitError),
        (503, ModelUnavailableError),
    ],
)
async def test_upstream_status(
    upstream: AsyncMock, status: int, expected: type[ModelError]
) -> None:
    upstream.return_value = httpx2.Response(status, json={"error": {"message": "private"}})
    with pytest.raises(expected) as caught:
        await chat.generate_reply("你好")

    assert isinstance(caught.value.__cause__, openai.APIStatusError)
    assert caught.value.__cause__.status_code == status
    assert "private" not in str(caught.value)
    upstream.assert_awaited_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("failure", "expected"),
    [(httpx2.ConnectError, ModelUnavailableError), (httpx2.ReadTimeout, ModelTimeoutError)],
)
async def test_transport_failure(
    upstream: AsyncMock, failure: type[Exception], expected: type[ModelError]
) -> None:
    upstream.side_effect = failure("offline transport error")
    with pytest.raises(expected):
        await chat.generate_reply("你好")
    upstream.assert_awaited_once()


@pytest.mark.anyio
async def test_call_deadline_cancels_wait(settings: ArkSettings, upstream: AsyncMock) -> None:
    settings.timeout_seconds = 0.1
    cancelled = asyncio.Event()

    async def slow_response(request: httpx2.Request) -> httpx2.Response:
        try:
            await asyncio.sleep(2)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return completion()

    upstream.side_effect = slow_response
    with pytest.raises(ModelTimeoutError) as caught:
        await chat.generate_reply("你好")
    assert isinstance(caught.value.__cause__, TimeoutError)
    assert cancelled.is_set()
    upstream.assert_awaited_once()


@pytest.mark.anyio
async def test_invalid_settings_stop_before_request(
    monkeypatch: pytest.MonkeyPatch, upstream: AsyncMock
) -> None:
    def invalid_settings() -> ArkSettings:
        return ArkSettings(_env_file=None, api_key="test", model_id="test", timeout_seconds=0)

    monkeypatch.setattr(chat, "ArkSettings", invalid_settings)
    with pytest.raises(ModelConfigError) as caught:
        await chat.generate_reply("你好")
    assert isinstance(caught.value.__cause__, ValidationError)
    upstream.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "choices",
    [[], [{"message": {"content": None}}], [{"message": {"content": " \t "}}]],
    ids=["empty-choices", "null-content", "blank-content"],
)
async def test_response_requires_text(upstream: AsyncMock, choices: list) -> None:
    upstream.return_value = completion(choices=choices)
    with pytest.raises(ModelInvalidResponseError):
        await chat.generate_reply("你好")


@pytest.mark.parametrize(
    "invalid_fields",
    [
        {"choices": [{"index": 0, "finish_reason": "stop"}]},
        {"usage": {"prompt_tokens": 59, "completion_tokens": 65, "total_tokens": -1}},
    ],
    ids=["missing-message", "negative-usage"],
)
def test_invalid_completion_returns_502(upstream: AsyncMock, invalid_fields: dict) -> None:
    upstream.return_value = completion(**invalid_fields)
    with TestClient(app) as client:
        response = client.post("/api/chat", json={"question": "private question"})
    assert response.status_code == 502
    assert response.json() == {
        "detail": {"code": "MODEL_INVALID_RESPONSE", "message": "模型返回结果异常，请重新尝试"}
    }
    upstream.assert_awaited_once()
