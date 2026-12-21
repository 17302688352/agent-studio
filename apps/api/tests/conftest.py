from unittest.mock import AsyncMock

import httpx2
import openai
import pytest

from agent_studio import chat
from agent_studio.config import ArkSettings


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
