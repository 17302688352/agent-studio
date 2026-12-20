import asyncio

from openai import (
    APIConnectionError,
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

# 模型服务地址
ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"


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


def build_payload(
    model_id: str,
    question: str,
) -> dict[str, object]:
    return {
        "model": model_id,
        "messages": [
            {
                "role": "system",
                "content": "你是一名专业的 AI 应用工程师，请使用中文简洁回答。",
            },
            {
                "role": "user",
                "content": question,
            },
        ],
        "stream": False,
    }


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
