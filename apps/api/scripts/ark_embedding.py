import asyncio
import math

import httpx2

from agent_studio.chat import ARK_BASE_URL
from agent_studio.config import ArkSettings


async def get_embedding(
    client: httpx2.AsyncClient,
    settings: ArkSettings,
    text: str,
) -> list[float]:
    # 1. 构造请求地址与请求头
    url = f"{ARK_BASE_URL}/embeddings/multimodal"
    headers = {
        "Authorization": f"Bearer {settings.api_key.get_secret_value()}",
    }

    # 2. 构造请求体
    payload = {
        "model": settings.embedding_model_id,
        "input": [
            {
                "type": "text",
                "text": text,
            }
        ],
        "instructions": (
            "Target_modality: text.\n"
            "Instruction:为文本生成语义表示，用于比较句子之间的语义相似度。\n"
            "Query:"
        ),
        "dimensions": 1024,
        "encoding_format": "float",
    }

    # 3. 发送 POST 请求
    response = await client.post(url, headers=headers, json=payload)

    # 4. 检查响应状态
    response.raise_for_status()

    # 5. 提取向量与 Token 用量
    data = response.json()
    embedding = data["data"]["embedding"]
    usage = data["usage"]

    print(f"文本: {text}")
    print(f"模型名称: {data.get('model', settings.embedding_model_id)}")
    print(f"向量维度: {len(embedding)}")
    print(f"向量前 5 个数值: {embedding[:5]}")
    print(f"Token 消耗: {usage}\n")

    # 6. 返回向量
    return embedding


def cosine_similarity(
    a: list[float],
    b: list[float],
) -> float:
    # 1. 计算两个向量的点积
    dot = sum(x * y for x, y in zip(a, b, strict=True))

    # 2. 分别计算两个向量的长度
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))

    # 3. 点积除以两个长度的乘积
    return dot / (norm_a * norm_b)


async def main() -> None:
    settings = ArkSettings()
    if not settings.embedding_model_id:
        raise ValueError("未配置向量模型 ARK_EMBEDDING_MODEL_ID")

    texts = [
        "如何升级 Vue 项目的依赖版本？",
        "怎样更新前端项目中的 npm 包？",
        "如何制作一杯冰美式咖啡？",
    ]

    print("========== 获取文本向量 ==========\n")
    embeddings: list[list[float]] = []
    async with httpx2.AsyncClient(timeout=settings.timeout_seconds) as client:
        for text in texts:
            embedding = await get_embedding(client, settings, text)
            embeddings.append(embedding)

    sim_ab = cosine_similarity(embeddings[0], embeddings[1])
    sim_ac = cosine_similarity(embeddings[0], embeddings[2])

    print("========== 余弦相似度 ==========\n")
    print(f"A 与 B 相似度（语义相近）: {sim_ab:.4f}")
    print(f"A 与 C 相似度（语义无关）: {sim_ac:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
