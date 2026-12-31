"""方舟每条文本请求返回一个向量。按输入键组装批次，不依赖完成顺序。"""

import asyncio
import hashlib
import json
import math
from dataclasses import dataclass

import httpx2

from agent_studio.chat import ARK_BASE_URL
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


def digest(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


@dataclass
class EmbeddingUsage:
    requests: int = 0
    retries: int = 0
    completed: int = 0
    tokens: int = 0
    missing_usage: int = 0
    peak: int = 0


class ArkEmbedder:
    dimensions = 1024
    endpoint = f"{ARK_BASE_URL}/embeddings/multimodal"

    # 多个批次共享这个实例的在途上限和启动间隔。客户端由调用方统一关闭。
    def __init__(
        self,
        client: httpx2.AsyncClient,
        settings: ArkSettings,
        *,
        concurrency: int = 4,
        requests_per_second: int = 5,
        retries: int = 2,
    ):
        if not settings.embedding_model_id:
            raise ModelConfigError("未配置 ARK_EMBEDDING_MODEL_ID")
        if concurrency < 1 or requests_per_second < 1 or retries < 0:
            raise ValueError("并发和每秒请求数必须为正，重试次数不能为负")
        self.model = settings.embedding_model_id
        self.client = client
        self._settings = settings
        self._workers = concurrency
        self._slots = asyncio.Semaphore(concurrency)
        self._gate = asyncio.Lock()
        self._interval = 1 / requests_per_second
        self._next = 0.0
        self._retries = retries
        self._active = 0

    def _payload(self, text: str) -> dict:
        return {
            "model": self.model,
            "input": [{"type": "text", "text": text}],
            "instructions": (
                "Target_modality: text.\n"
                "Instruction:为文本生成语义表示，用于比较句子之间的语义相似度。\n"
                "Query:"
            ),
            "dimensions": self.dimensions,
            "encoding_format": "float",
        }

    # 只哈希实际的模型输入；密钥、文档 ID、片段位置都不参与。
    def key(self, text: str) -> str:
        return digest([self.endpoint, self._payload(text)])

    async def _pace(self) -> None:
        loop = asyncio.get_running_loop()
        async with self._gate:
            while (delay := self._next - loop.time()) > 0:
                await asyncio.sleep(delay)
            self._next = loop.time() + self._interval

    def _decode(self, response: httpx2.Response, usage: EmbeddingUsage) -> list[float]:
        try:
            body = response.json()
            tokens = (body.get("usage") or {}).get("total_tokens")
            if type(tokens) is int and tokens >= 0:
                usage.tokens += tokens
            else:
                usage.missing_usage += 1
            values = body["data"]["embedding"]
            if (
                not isinstance(values, list)
                or len(values) != self.dimensions
                or not all(type(v) in (float, int) and math.isfinite(v) for v in values)
                or not any(values)
            ):
                raise ValueError
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
            raise ModelInvalidResponseError("方舟返回的向量格式或维度异常") from None
        usage.completed += 1
        return values

    # 重试也要排队；退避期间归还并发名额。429 的冷却时间对同一实例生效。
    async def _one(self, text: str, usage: EmbeddingUsage) -> list[float]:
        for attempt in range(self._retries + 1):
            delay = 0.5 * 2**attempt
            try:
                async with self._slots:
                    await self._pace()
                    usage.requests += 1
                    usage.retries += int(attempt > 0)
                    self._active += 1
                    usage.peak = max(usage.peak, self._active)
                    try:
                        response = await self.client.post(
                            self.endpoint,
                            json=self._payload(text),
                            headers={
                                "Authorization": f"Bearer {self._settings.api_key.get_secret_value()}"
                            },
                            timeout=self._settings.timeout_seconds,
                        )
                    finally:
                        self._active -= 1
            except httpx2.TimeoutException:
                error = ModelTimeoutError("向量请求超时")
            except httpx2.TransportError:
                error = ModelUnavailableError("向量服务连接失败")
            else:
                status = response.status_code
                if status == 200:
                    return self._decode(response, usage)
                if status in (401, 403):
                    raise ModelConfigError("向量模型认证或授权失败")
                if status == 429:
                    retry_after = response.headers.get("Retry-After", "")
                    if retry_after.isdecimal():
                        delay = max(delay, int(retry_after))
                    cooldown = min(delay, self._settings.timeout_seconds)
                    self._next = max(self._next, asyncio.get_running_loop().time() + cooldown)
                    error = ModelRateLimitError("向量服务限流")
                elif status == 408 or 500 <= status < 600:
                    error = ModelUnavailableError(f"向量服务暂时不可用 HTTP {status}")
                else:
                    raise ModelUpstreamError(f"向量请求失败 HTTP {status}")
            if attempt == self._retries or delay > self._settings.timeout_seconds:
                raise error
            await asyncio.sleep(delay)
        raise AssertionError("unreachable")

    # 固定数量的协程消费去重后的输入，任一失败即取消其余任务并等待清理。
    async def embed_many(self, inputs: dict[str, str], usage: EmbeddingUsage) -> dict[str, list[float]]:
        pending = iter(inputs.items())
        vectors = {}

        async def worker() -> None:
            for key, text in pending:
                vectors[key] = await self._one(text, usage)

        try:
            async with asyncio.TaskGroup() as group:
                for _ in range(min(self._workers, len(inputs))):
                    group.create_task(worker())
        except* ModelError as errors:
            raise errors.exceptions[0] from None
        return vectors
