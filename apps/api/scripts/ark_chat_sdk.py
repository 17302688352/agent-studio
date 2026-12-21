import asyncio
import time

from openai import AsyncOpenAI

from agent_studio.chat import ARK_BASE_URL, build_payload
from agent_studio.config import ArkSettings
from scripts.ark_chat import display_tokens
from scripts.ark_tool_call import TOOLS


async def main() -> None:
    # 1. 实例化 ArkSettings
    settings = ArkSettings()

    # 2. 定义与之前完全相同的问题
    question = (
        "请使用工具查询 npm 上 vue 的 latest 当前指向哪个版本，"
        "只回答包名、版本和来源链接。"
    )

    # 3. 复用 build_payload()
    payload = build_payload(model_id=settings.model_id, question=question)

    # 4. 创建 AsyncOpenAI 客户端
    async with AsyncOpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url=ARK_BASE_URL,
        timeout=settings.timeout_seconds,
        max_retries=0,
    ) as client:
        # 5. 开始计时
        start = time.perf_counter()

        # 6. 调用 chat.completions.create()
        completion = await client.chat.completions.create(**payload, tools=TOOLS, tool_choice="auto")

        # 7. 结束计时
        elapsed = time.perf_counter() - start

    # 8. 打印响应对象的类型
    print("========== 模型调用结果 ==========\n")
    print(f"响应类型: {type(completion).__name__}")

    # 9. 提取 choice、message、usage
    choice = completion.choices[0]
    message = choice.message
    usage = completion.usage

    # 10. 打印模型名称、耗时、角色和结束原因
    print(f"模型名称: {completion.model}")
    print(f"请求耗时: {elapsed * 1000:.0f} ms")
    print(f"消息角色: {message.role}")
    print(f"结束原因: {choice.finish_reason}")

    # 11. 打印 Token 统计
    prompt_details = usage.prompt_tokens_details if usage else None
    completion_details = usage.completion_tokens_details if usage else None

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

    # 12. 打印模型回答
    print("\n========== 模型回答 ==========\n")
    print(message.content)


if __name__ == "__main__":
    asyncio.run(main())
