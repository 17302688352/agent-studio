import asyncio
import time

import httpx2

from agent_studio.chat import ARK_BASE_URL, build_payload
from agent_studio.config import ArkSettings

ARK_CHAT_URL = f"{ARK_BASE_URL}/chat/completions"


def display_tokens(value: int | None) -> str:
    return "未知" if value is None else str(value)


async def main() -> None:
    # 1. 实例化 ArkSettings，读取配置
    settings = ArkSettings()
    # 2. 定义本次用户问题
    question = "请用一句话解释什么是 AI Agent。"
    # 3. 构建 Authorization 请求头
    headers = {
        "Authorization": f"Bearer {settings.api_key.get_secret_value()}",
    }
    # 4. 调用写好的 build_payload()
    payload = build_payload(model_id=settings.model_id, question=question)
    # 5. 使用 async with 创建 HTTPX2 异步客户端并统计耗时
    async with httpx2.AsyncClient(timeout=settings.timeout_seconds) as client:
        # 6. await 发送 POST 请求
        start = time.perf_counter()
        response = await client.post(ARK_CHAT_URL, headers=headers, json=payload)
        elapsed = time.perf_counter() - start

    # 7. 检查请求是否成功并解析返回的 JSON
    response.raise_for_status()
    data = response.json()

    choice = data["choices"][0]
    message = choice["message"]
    usage = data.get("usage") or {}

    prompt_details = usage.get("prompt_tokens_details") or {}
    completion_details = usage.get("completion_tokens_details") or {}

    print("========== 模型调用结果 ==========\n")
    print(f"HTTP 状态码: {response.status_code}")
    print(f"模型名称: {data.get('model', settings.model_id)}")
    print(f"请求耗时: {elapsed * 1000:.0f} ms")
    print(f"消息角色: {message.get('role', '')}")
    print(f"结束原因: {choice.get('finish_reason', '')}")

    print("\n========== Token 统计 ==========\n")
    print(f"输入 Token: {display_tokens(usage.get('prompt_tokens'))}")
    print(f"输出 Token: {display_tokens(usage.get('completion_tokens'))}")
    print(f"推理 Token: {display_tokens(completion_details.get('reasoning_tokens'))}")
    print(f"缓存命中: {display_tokens(prompt_details.get('cached_tokens'))}")
    print(f"总 Token: {display_tokens(usage.get('total_tokens'))}")

    print("\n========== 模型回答 ==========\n")
    print(message["content"])


if __name__ == "__main__":
    asyncio.run(main())
