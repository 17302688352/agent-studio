from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager

from agent_studio.database import (
    build_app_engine,
    build_session_factory,
)

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from agent_studio.chat import (
    ChatRequest,
    ChatResponse,
    ReplyEvent,
    generate_reply,
    stream_reply,
)
from agent_studio.exceptions import ModelError

from typing import Literal

from agent_studio.agents.router import router as agents_router
from agent_studio.models.router import router as models_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = build_app_engine()

    app.state.session_factory = build_session_factory(engine)

    try:
        yield
    finally:
        await engine.dispose()

app = FastAPI(
    title="Agent Studio API",
    description="Agent Studio 后端服务",
    version="0.1.0",
    lifespan=lifespan,
)

# 创建 FastAPI 实例之后注册路由
app.include_router(agents_router)
app.include_router(models_router)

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


@app.exception_handler(ModelError)
async def model_error_handler(
    request: Request,
    exc: ModelError,
) -> JSONResponse:
    # 1. 从异常中获取业务错误码
    code = exc.code

    # 2. 从映射表查找 HTTP 状态码和提示信息，未找到时使用 MODEL_ERROR 通用配置
    status_code, message = MODEL_ERROR_RESPONSES.get(
        code,
        MODEL_ERROR_RESPONSES["MODEL_ERROR"],
    )

    body = ModelErrorResponse(detail=ModelErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


@app.get("/", tags=["System"], summary="获取服务信息")
async def root() -> dict[str, str]:
    return {"name": app.title, "version": app.version}


@app.get("/health", tags=["System"], summary="服务存活检查")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/api/chat",
    tags=["Chat"],
    summary="发送单轮对话",
    responses={
        502: {"model": ModelErrorResponse, "description": "上游请求失败或模型响应无效"},
        503: {"model": ModelErrorResponse, "description": "模型服务限流、不可用或配置异常"},
        504: {"model": ModelErrorResponse, "description": "模型调用超时"},
    },
)
async def chat(body: ChatRequest) -> ChatResponse:
    return await generate_reply(body.question)


def encode_sse(event: ReplyEvent | StreamError) -> str:
    # 1. 获取事件类型
    event_type = event.type

    # 2. 将事件转换为 JSON 字符串，排除 type
    data = event.model_dump_json(exclude={"type"})

    # 3. 拼接 SSE 文本
    return f"event: {event_type}\ndata: {data}\n\n"


async def stream_sse(
    question: str,
) -> AsyncIterator[str]:
    try:
        async with aclosing(stream_reply(question)) as events:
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


@app.post(
    "/api/chat/stream",
    tags=["Chat"],
    summary="发送流式对话",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "SSE 流式响应",
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                }
            },
        }
    },
)
async def chat_stream(body: ChatRequest) -> StreamingResponse:
    return StreamingResponse(
        stream_sse(body.question),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
