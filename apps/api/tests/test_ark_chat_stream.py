import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx2
import openai
import pytest

from agent_studio.config import ArkSettings


@pytest.fixture
def stream_script(monkeypatch: pytest.MonkeyPatch):
    # 和 python -m scripts.ark_chat_stream 一样从 apps/api 加载实验脚本。
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import ark_chat_stream

    settings = ArkSettings(
        _env_file=None, api_key="offline-test", model_id="test-model", timeout_seconds=1
    )
    monkeypatch.setattr(ark_chat_stream, "ArkSettings", lambda: settings)

    def run_with(body: httpx2.AsyncByteStream, timeout: float = 1):
        settings.timeout_seconds = timeout

        def respond(request: httpx2.Request) -> httpx2.Response:
            payload = json.loads(request.content)
            assert payload["stream"] is True
            assert payload["stream_options"]["include_usage"] is True
            return httpx2.Response(200, headers={"Content-Type": "text/event-stream"}, stream=body)

        def client(**kwargs):
            http = httpx2.AsyncClient(transport=httpx2.MockTransport(respond))
            return openai.AsyncOpenAI(http_client=http, **kwargs)

        monkeypatch.setattr(ark_chat_stream, "AsyncOpenAI", client)
        return ark_chat_stream.main()

    return ark_chat_stream, run_with


def event(delta=None, finish=None, usage=None) -> bytes:
    choices = [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": finish}]
    data = {"object": "chat.completion.chunk", "choices": choices, "usage": usage}
    return f"data: {json.dumps(data, ensure_ascii=False)}\r\n\r\n".encode()


@pytest.mark.anyio
async def test_split_utf8_and_final_usage(stream_script, monkeypatch, capsys):
    script, run_with = stream_script
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(script, "time", SimpleNamespace(perf_counter=lambda: clock.now))

    class SplitBody(httpx2.AsyncByteStream):
        async def __aiter__(self):
            clock.now = 0.01
            yield event({"role": "assistant", "reasoning_content": "private"})
            clock.now = 0.02
            yield event({"content": " "})
            text = event({"content": "你"})
            cut = text.index("你".encode()) + 1
            yield text[:cut]
            clock.now = 0.04
            yield text[cut:] + event({"content": "好"}) + event({}, "stop")
            clock.now = 0.05
            yield event(usage={"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7})
            yield b"data: [DONE]\r\n\r\n"

    await run_with(SplitBody())
    output = capsys.readouterr().out
    assert " 你好" in output and "private" not in output
    assert "Chunk 总数: 6" in output
    assert "首个 Chunk 耗时: 10 ms" in output
    assert "首段正文耗时: 40 ms" in output
    assert "总请求耗时: 50 ms" in output
    assert "结束原因: stop" in output and "总 Token: 7" in output


@pytest.mark.anyio
async def test_deadline_includes_reading_and_closes_stream(stream_script):
    _, run_with = stream_script

    class SlowBody(httpx2.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            yield event({"content": "开始"})
            await asyncio.sleep(1)
            yield b"data: [DONE]\n\n"

        async def aclose(self):
            self.closed = True

    body = SlowBody()
    with pytest.raises(TimeoutError):
        await run_with(body, timeout=0.1)
    assert body.closed
