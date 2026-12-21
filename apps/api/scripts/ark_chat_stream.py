import asyncio
import time

from openai import AsyncOpenAI

from agent_studio.chat import ARK_BASE_URL, build_payload
from agent_studio.config import ArkSettings
from scripts.ark_chat import display_tokens


def format_ms(value: float | None) -> str:
    return "未知" if value is None else f"{value:.0f} ms"


async def main() -> None:
    settings = ArkSettings()
    question = "请用一句话解释什么是 AI Agent。"

    payload = {
        **build_payload(model_id=settings.model_id, question=question),
        "stream": True,
        "stream_options": {"include_usage": True},
    }

    chunk_count = 0
    first_chunk_ms: float | None = None
    first_content_ms: float | None = None
    finish_reason: str | None = None
    usage = None

    async with AsyncOpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url=ARK_BASE_URL,
        timeout=settings.timeout_seconds,
        max_retries=0,
    ) as client:
        print("========== 流式模型调用 ==========\n")
        start = time.perf_counter()
        async with asyncio.timeout(settings.timeout_seconds):
            stream = await client.chat.completions.create(**payload)
            async with stream:
                print(f"响应类型: {type(stream).__name__}")
                print("\n========== 模型回答 ==========\n")

                async for chunk in stream:
                    # 1. 累加 chunk_count
                    chunk_count += 1

                    # 2. 计算当前片段到达耗时
                    elapsed_ms = (time.perf_counter() - start) * 1000

                    # 3. 第一次收到 Chunk 时记录 first_chunk_ms
                    if first_chunk_ms is None:
                        first_chunk_ms = elapsed_ms

                    # 4. 如果存在 usage，保存用量信息
                    if chunk.usage is not None:
                        usage = chunk.usage

                    # 5. 如果 choices 为空，跳过本次循环
                    if not chunk.choices:
                        continue

                    # 6. 获取第一个 choice
                    choice = chunk.choices[0]

                    # 7. 如果存在 finish_reason，保存结束原因
                    if choice.finish_reason is not None:
                        finish_reason = choice.finish_reason

                    # 8. 获取 choice.delta.content
                    content = choice.delta.content

                    # 9. 如果首次出现有效正文，记录 first_content_ms
                    if first_content_ms is None and content and content.strip():
                        first_content_ms = elapsed_ms

                    # 10. 实时打印正文
                    if content:
                        print(content, end="", flush=True)

            total_ms = (time.perf_counter() - start) * 1000

    prompt_details = usage.prompt_tokens_details if usage else None
    completion_details = usage.completion_tokens_details if usage else None

    print("\n\n========== 性能统计 ==========\n")
    print(f"Chunk 总数: {chunk_count}")
    print(f"首个 Chunk 耗时: {format_ms(first_chunk_ms)}")
    print(f"首段正文耗时: {format_ms(first_content_ms)}")
    print(f"总请求耗时: {format_ms(total_ms)}")
    print(f"结束原因: {finish_reason or '未知'}")

    print("\n========== Token 统计 ==========\n")
    print(f"输入 Token: {display_tokens(usage.prompt_tokens if usage else None)}")
    print(f"输出 Token: {display_tokens(usage.completion_tokens if usage else None)}")
    print(
        f"推理 Token: {display_tokens(completion_details.reasoning_tokens if completion_details else None)}"
    )
    print(
        f"缓存命中: {display_tokens(prompt_details.cached_tokens if prompt_details else None)}"
    )
    print(f"总 Token: {display_tokens(usage.total_tokens if usage else None)}")


if __name__ == "__main__":
    asyncio.run(main())
