import asyncio
import json
from typing import Literal

import httpx2
from openai import AsyncOpenAI
from pydantic import BaseModel

from agent_studio.chat import ARK_BASE_URL, build_payload
from agent_studio.config import ArkSettings


class NpmLatestArgs(BaseModel):
    package: Literal["vue", "vite"]


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_npm_latest",
            "description": (
                "查询指定 npm 包的 latest 最新版本。"
                "当用户询问 Vue 或 Vite 的最新版本时使用。"
                "返回包名、版本号和来源链接。"
            ),
            "parameters": NpmLatestArgs.model_json_schema(),
        },
    }
]


async def get_npm_latest(
    package: str,
) -> dict[str, str]:
    # 1. 构建 npm 请求地址
    url = f"https://registry.npmjs.org/{package}/latest"

    # 2. 创建 httpx2 异步客户端
    async with httpx2.AsyncClient(timeout=10.0) as client:
        # 3. 发送 GET 请求
        response = await client.get(url)

    # 4. 检查 HTTP 状态码
    response.raise_for_status()

    # 5. 获取 JSON 数据
    data = response.json()

    # 6. 返回包名、版本和来源地址
    return {
        "name": data["name"],
        "version": data["version"],
        "source": url,
    }


async def main() -> None:
    settings = ArkSettings()
    question = "Vue 现在最新的版本是什么？"

    payload = {
        **build_payload(model_id=settings.model_id, question=question),
        "tools": TOOLS,
    }

    async with AsyncOpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url=ARK_BASE_URL,
        timeout=settings.timeout_seconds,
        max_retries=0,
    ) as client:
        # 第一次模型请求
        first_completion = await client.chat.completions.create(**payload)
        first_choice = first_completion.choices[0]
        message = first_choice.message
        tool_calls = message.tool_calls

        print("========== 第一次模型调用 ==========\n")
        print(f"结束原因: {first_choice.finish_reason}")
        print(f"消息角色: {message.role}")
        print(f"消息正文: {message.content}")
        print(f"是否存在工具调用: {bool(tool_calls)}")

        # 这个单工具实验只回填一条结果，避免发送不完整的工具调用历史。
        if not tool_calls or len(tool_calls) != 1:
            raise ValueError(f"预期恰好一次工具调用，实际收到 {len(tool_calls or [])} 次")

        tool_call = tool_calls[0]
        print(f"工具调用 ID: {tool_call.id}")
        print(f"工具名称: {tool_call.function.name}")
        print(f"工具参数: {tool_call.function.arguments}")
        print(f"工具参数的数据类型: {type(tool_call.function.arguments).__name__}")

        # 第一步：校验工具名称
        if tool_call.function.name != "get_npm_latest":
            raise ValueError(f"未知的工具名称: {tool_call.function.name}")

        # 第二步：解析并校验参数
        args = NpmLatestArgs.model_validate_json(tool_call.function.arguments)

        # 第三步：执行真实工具
        result = await get_npm_latest(args.package)
        print("\n========== 工具执行结果 ==========\n")
        print(result)

        # 第四步：构造第二次请求的消息历史
        messages = list(payload["messages"])
        messages.append(message.model_dump(exclude_none=True))
        messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": json.dumps(result, ensure_ascii=False),
            }
        )

        # 第五步：第二次请求模型（不提供 tools，只生成最终回答）
        second_completion = await client.chat.completions.create(
            model=settings.model_id,
            messages=messages,
            stream=False,
        )
        second_choice = second_completion.choices[0]

        print("\n========== 第二次模型调用 ==========\n")
        print(f"结束原因: {second_choice.finish_reason}")
        print(f"最终回答: {second_choice.message.content}")


if __name__ == "__main__":
    asyncio.run(main())

