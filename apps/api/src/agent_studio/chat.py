import anyio
import asyncio
import logging
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from json import JSONDecodeError
from typing import Literal

from openai import (
    APIConnectionError,
    APIError,
    APIResponseValidationError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    InternalServerError,
    PermissionDeniedError,
    RateLimitError,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent_studio.config import ArkSettings
from agent_studio.exceptions import (
    ModelConfigError,
    ModelInvalidResponseError,
    ModelRateLimitError,
    ModelTimeoutError,
    ModelUnavailableError,
    ModelUpstreamError,
)
from agent_studio.tools.calls import (
    ToolCall,
    ToolCallAssembler,
)

# 模型服务地址
ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"

DEFAULT_SYSTEM_PROMPT = "你是一名专业的 AI 应用工程师，请使用中文简洁回答。"

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=2000)


class TokenUsage(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class ChatResponse(BaseModel):
    answer: str
    model: str
    finish_reason: str
    usage: TokenUsage | None = None


class ReplyDelta(BaseModel):
    type: Literal["delta"] = "delta"
    content: str


class ReplyDone(BaseModel):
    type: Literal["done"] = "done"
    model: str
    finish_reason: str
    usage: TokenUsage | None = None


# 单次模型决策要求调用工具，尚未执行工具，也尚未结束整个 Turn。
class ToolCallsReady(BaseModel):
    type: Literal["tool_calls"] = "tool_calls"
    model: str
    calls: list[ToolCall]
    usage: TokenUsage | None = None


ReplyEvent = ReplyDelta | ReplyDone
type DecisionEvent = ReplyEvent | ToolCallsReady


# 普通对话按系统提示、历史问答和当前问题的顺序组装上下文。
def build_messages(
    question: str,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    history: Sequence[dict[str, str]] = (),
) -> list[dict[str, object]]:
    return [
        {"role": "system", "content": system_prompt},
        *(dict(message) for message in history),
        {"role": "user", "content": question},
    ]


# 非流式入口和流式入口共用相同的历史消息顺序。
def build_payload(
    model_id: str,
    question: str,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    max_tokens: int | None = None,
    history: Sequence[dict[str, str]] = (),
) -> dict[str, object]:
    payload: dict[str, object] = {
        "model": model_id,
        "messages": build_messages(question, system_prompt=system_prompt, history=history),
        "stream": False,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    return payload


async def generate_reply(question: str) -> ChatResponse:
    # 1. 获取配置
    try:
        settings = ArkSettings()
    except ValidationError as exc:
        raise ModelConfigError("模型配置无效") from exc

    # 2. 构建请求体
    payload = build_payload(model_id=settings.model_id, question=question)

    # 3. 创建异步 SDK 客户端
    async with AsyncOpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url=ARK_BASE_URL,
        timeout=settings.timeout_seconds,
        max_retries=0,
    ) as client:
        # 4. 调用真实模型
        try:
            async with asyncio.timeout(settings.timeout_seconds):
                completion = await client.chat.completions.create(**payload)
        except (TimeoutError, APITimeoutError) as exc:
            raise ModelTimeoutError("模型调用超时") from exc
        except RateLimitError as exc:
            raise ModelRateLimitError("模型服务请求过于频繁") from exc
        except (AuthenticationError, PermissionDeniedError) as exc:
            raise ModelConfigError("模型鉴权或权限配置异常") from exc
        except (APIConnectionError, InternalServerError) as exc:
            raise ModelUnavailableError("模型服务暂时不可用") from exc
        except APIResponseValidationError as exc:
            raise ModelInvalidResponseError("模型响应格式不符合预期") from exc
        except APIStatusError as exc:
            raise ModelUpstreamError("模型上游服务返回异常状态") from exc

    # 5. 检查 choices 是否为空
    if not completion.choices:
        raise ModelInvalidResponseError("模型未返回任何候选结果")

    # 6. 获取第一个 choice
    choice = completion.choices[0]

    # 7. 检查回答正文是否有效
    if choice is None or choice.message is None:
        raise ModelInvalidResponseError("模型未返回消息")
    answer = choice.message.content
    if not isinstance(answer, str) or not answer.strip():
        raise ModelInvalidResponseError("模型返回了空回答")

    # 8. 只转换上游数据的校验异常，保留配置错误与响应错误的区别。
    usage = completion.usage
    try:
        token_usage = None
        if usage is not None:
            token_usage = TokenUsage(
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                total_tokens=usage.total_tokens,
            )

        return ChatResponse(
            answer=answer,
            model=completion.model or settings.model_id,
            finish_reason=choice.finish_reason or "unknown",
            usage=token_usage,
        )
    except ValidationError as exc:
        raise ModelInvalidResponseError("模型响应字段校验失败") from exc


# 保留现有聊天入口，提前停止消费时一并关闭上游决策流。
async def stream_reply(
    question: str,
    *,
    model_id: str | None = None,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    max_tokens: int | None = None,
    history: Sequence[dict[str, str]] = (),
) -> AsyncGenerator[ReplyEvent, None]:
    messages = build_messages(question, system_prompt=system_prompt, history=history)
    events = stream_decision(messages, model_id=model_id, max_tokens=max_tokens)
    async with aclosing(events):
        async for event in events:
            if isinstance(event, ToolCallsReady):
                raise ModelInvalidResponseError("普通对话不支持工具调用")
            yield event


# 一次决策只请求一次模型，工具执行和结果回填由 Agent Loop 负责。
async def stream_decision(
    messages: Sequence[dict[str, object]],
    *,
    model_id: str | None = None,
    max_tokens: int | None = None,
    tools: Sequence[dict[str, object]] = (),
) -> AsyncGenerator[DecisionEvent, None]:
    try:
        settings = ArkSettings()
    except ValidationError as exc:
        raise ModelConfigError("模型配置无效") from exc

    resolved_model_id = (
        settings.model_id if model_id is None else model_id
    )

    payload: dict[str, object] = {
        "model": resolved_model_id,
        "messages": list(messages),
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    if tools:
        payload["tools"] = list(tools)

    # 每次请求从独立的缓冲区开始，下一次模型决策可以再次使用 index 0。
    assembler = ToolCallAssembler()
    finish_reason: str | None = None
    usage = None
    has_content = False
    model = resolved_model_id

    async with AsyncOpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url=ARK_BASE_URL,
        timeout=settings.timeout_seconds,
        max_retries=0,
    ) as client:
        stream = None
        try:
            # 两次取值之间由消费方控制任务，不让超时定时器跨越 yield。
            deadline = asyncio.get_running_loop().time() + settings.timeout_seconds
            async with asyncio.timeout_at(deadline):
                stream = await client.chat.completions.create(**payload)
            async with stream:
                while True:
                    if asyncio.get_running_loop().time() >= deadline:
                        raise TimeoutError
                    async with asyncio.timeout_at(deadline):
                        chunk = await anext(stream, None)
                    if chunk is None:
                        break
                    if chunk.model:
                        model = chunk.model
                    if chunk.usage is not None:
                        usage = chunk.usage
                    if not chunk.choices:
                        continue

                    choice = chunk.choices[0]
                    if choice.finish_reason is not None:
                        finish_reason = choice.finish_reason

                    delta = choice.delta
                    if delta is None:
                        continue
                    for part in delta.tool_calls or ():
                        assembler.add(part)

                    content = delta.content
                    if isinstance(content, str) and content:
                        if content.strip():
                            has_content = True
                        yield ReplyDelta(content=content)
        except asyncio.CancelledError:
            # 1. 依次处理 stream 和 client
            for resource in (stream, client):
                # 2. 如果资源尚未创建，跳过
                if resource is None:
                    continue

                # 3. 使用带有超时保护的清理作用域
                try:
                    with anyio.move_on_after(2, shield=True):
                        # 4. 异步关闭当前资源
                        await resource.close()
                except Exception:
                    # 5. 清理失败时，不能阻止下一个资源清理
                    logger.warning("取消流式调用后清理资源失败", exc_info=True)

            # 6. 重新抛出取消异常
            raise
        except (TimeoutError, APITimeoutError) as exc:
            raise ModelTimeoutError("模型调用超时") from exc
        except RateLimitError as exc:
            raise ModelRateLimitError("模型服务请求过于频繁") from exc
        except (AuthenticationError, PermissionDeniedError) as exc:
            raise ModelConfigError("模型鉴权或权限配置异常") from exc
        except (APIConnectionError, InternalServerError) as exc:
            raise ModelUnavailableError("模型服务暂时不可用") from exc
        except (APIResponseValidationError, JSONDecodeError, UnicodeDecodeError) as exc:
            raise ModelInvalidResponseError("模型响应格式不符合预期") from exc
        except APIError as exc:
            raise ModelUpstreamError("模型流式请求失败") from exc

    # 结束原因之后仍可能有单独的用量分片，读完整个流再决定返回哪种事件。
    if finish_reason is None:
        raise ModelInvalidResponseError("模型未返回结束原因")

    try:
        token_usage = None
        if usage is not None:
            token_usage = TokenUsage(
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                total_tokens=usage.total_tokens,
            )

        # 工具请求可以没有正文，只有直接回答才要求非空文本。
        if finish_reason == "tool_calls":
            if not tools or not assembler.has_calls():
                raise ModelInvalidResponseError("模型请求了未开放的工具或缺少调用分片")
            yield ToolCallsReady(
                model=model,
                calls=assembler.build(),
                usage=token_usage,
            )
            return

        if assembler.has_calls():
            raise ModelInvalidResponseError("工具调用分片与模型结束原因不一致")
        if not has_content:
            raise ModelInvalidResponseError("模型返回了空回答")

        yield ReplyDone(
            model=model,
            finish_reason=finish_reason,
            usage=token_usage,
        )
    except ValidationError as exc:
        raise ModelInvalidResponseError("模型响应字段校验失败") from exc
