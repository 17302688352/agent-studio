from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Literal

from fastapi import status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from agent_studio.chat import ReplyEvent
from agent_studio.exceptions import ModelError

SSE_RESPONSE = {
    "description": "SSE 流式响应",
    "content": {"text/event-stream": {"schema": {"type": "string"}}},
}

MODEL_ERROR_RESPONSES: dict[str, tuple[int, str]] = {
    "MODEL_TIMEOUT": (
        status.HTTP_504_GATEWAY_TIMEOUT,
        "模型响应超时，请稍后重试",
    ),
    "MODEL_RATE_LIMITED": (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "模型服务繁忙，请稍后重试",
    ),
    "MODEL_CONFIG_ERROR": (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "模型服务配置异常，请联系管理员",
    ),
    "MODEL_UNAVAILABLE": (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "模型服务暂时不可用，请稍后重试",
    ),
    "MODEL_INVALID_RESPONSE": (
        status.HTTP_502_BAD_GATEWAY,
        "模型返回结果异常，请重新尝试",
    ),
    "MODEL_UPSTREAM_ERROR": (
        status.HTTP_502_BAD_GATEWAY,
        "模型服务请求失败",
    ),
    "MODEL_ERROR": (
        status.HTTP_502_BAD_GATEWAY,
        "模型服务调用失败，请稍后重试",
    ),
}


class ModelErrorDetail(BaseModel):
    code: str
    message: str


class StreamError(ModelErrorDetail):
    type: Literal["error"] = "error"


class ModelErrorResponse(BaseModel):
    detail: ModelErrorDetail


def encode_sse(event: ReplyEvent | StreamError) -> str:
    # 1. 获取事件类型
    event_type = event.type

    # 2. 将事件转换为 JSON 字符串，排除 type
    data = event.model_dump_json(exclude={"type"})

    # 3. 拼接 SSE 文本
    return f"event: {event_type}\ndata: {data}\n\n"


async def stream_sse(
    events: AsyncGenerator[ReplyEvent, None],
) -> AsyncGenerator[str, None]:
    try:
        async with aclosing(events):
            async for event in events:
                yield encode_sse(event)
    except ModelError as exc:
        # 1. 获取业务错误码
        code = exc.code

        # 2. 从 MODEL_ERROR_RESPONSES 获取安全提示信息
        _, message = MODEL_ERROR_RESPONSES.get(
            code,
            MODEL_ERROR_RESPONSES["MODEL_ERROR"],
        )

        # 3. 构造 StreamError
        error_event = StreamError(code=code, message=message)

        # 4. 编码并 yield 错误事件
        yield encode_sse(error_event)


def sse_response(
    events: AsyncGenerator[ReplyEvent, None],
    *,
    headers: dict[str, str] | None = None,
) -> StreamingResponse:
    return StreamingResponse(
        stream_sse(events),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            **(headers or {}),
        },
    )
