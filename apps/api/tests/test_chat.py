from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from agent_studio.chat import ChatResponse, TokenUsage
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

client = TestClient(app)


@pytest.mark.parametrize(
    ("error_type", "status", "code", "message"),
    [
        (ModelTimeoutError, 504, "MODEL_TIMEOUT", "模型响应超时，请稍后重试"),
        (ModelRateLimitError, 503, "MODEL_RATE_LIMITED", "模型服务繁忙，请稍后重试"),
        (ModelConfigError, 503, "MODEL_CONFIG_ERROR", "模型服务配置异常，请联系管理员"),
        (ModelUnavailableError, 503, "MODEL_UNAVAILABLE", "模型服务暂时不可用，请稍后重试"),
        (ModelInvalidResponseError, 502, "MODEL_INVALID_RESPONSE", "模型返回结果异常，请重新尝试"),
        (ModelUpstreamError, 502, "MODEL_UPSTREAM_ERROR", "模型服务请求失败"),
        (ModelError, 502, "MODEL_ERROR", "模型服务调用失败，请稍后重试"),
    ],
    ids=["timeout", "rate-limit", "config", "unavailable", "invalid", "upstream", "base"],
)
def test_chat_model_error(
    error_type: type[ModelError], status: int, code: str, message: str
) -> None:
    question = "请用一句话解释什么是 AI Agent。"
    internal_message = "internal-sensitive-test-message"
    reply = AsyncMock(side_effect=error_type(internal_message))
    with patch("agent_studio.main.generate_reply", reply):
        response = client.post("/api/chat", json={"question": question})

    assert response.status_code == status
    assert response.json() == {"detail": {"code": code, "message": message}}
    assert internal_message not in response.text
    reply.assert_awaited_once_with(question)


@pytest.mark.parametrize(
    "payload",
    [{}, {"question": None}, {"question": ""}, {"question": " \t\n "}, {"question": "a" * 2001}],
    ids=["missing", "null", "empty", "whitespace", "too-long"],
)
def test_chat_invalid_question(payload: dict[str, object]) -> None:
    with patch("agent_studio.main.generate_reply") as reply:
        response = client.post("/api/chat", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "question"]
    reply.assert_not_called()


def test_chat_success() -> None:
    result = ChatResponse(
        answer="AI Agent 可以自主规划并调用工具。",
        model="test-model",
        finish_reason="stop",
        usage=TokenUsage(prompt_tokens=59, completion_tokens=65, total_tokens=124),
    )
    with patch("agent_studio.main.generate_reply", return_value=result) as reply:
        response = client.post("/api/chat", json={"question": "  什么是 AI Agent？  "})

    reply.assert_awaited_once_with("什么是 AI Agent？")
    assert response.status_code == 200
    assert response.json() == {
        "answer": result.answer,
        "model": "test-model",
        "finish_reason": "stop",
        "usage": {"prompt_tokens": 59, "completion_tokens": 65, "total_tokens": 124},
    }
