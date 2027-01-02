"""只为锁定的开发题和官方原文准备向量，缓存按实际方舟输入寻址。"""

import json
from dataclasses import asdict
from time import perf_counter

from agent_studio.database import build_app_engine, build_session_factory
from agent_studio.knowledge.embedding import ArkEmbedder, EmbeddingUsage
from agent_studio.knowledge.ingest import SplitConfig, _cached, _plan
from agent_studio.knowledge.models import KnowledgeBase
from scripts.vite_corpus import API
from scripts.vite_dataset import Dataset
from scripts.vite_import import DESCRIPTION, NAME, read_sources
from sqlalchemy import select

OUTPUT = API / ".data" / "rag" / "evaluation"
CONFIGS = (SplitConfig("heading", 500, 0), SplitConfig("fixed", 500, 0))


# 只复用正式示例库内同模型、同输入的向量，整个 HTTP 阶段不占用连接。
async def _existing(embedder: ArkEmbedder, keys: list[str]):
    engine = build_app_engine()
    try:
        async with build_session_factory(engine)() as session:
            base_id = (
                await session.scalars(
                    select(KnowledgeBase.id).where(
                        KnowledgeBase.name == NAME,
                        KnowledgeBase.description == DESCRIPTION,
                        KnowledgeBase.deleted_at.is_(None),
                    )
                )
            ).one_or_none()
            if not base_id:
                return {}
            return await _cached(session, base_id, embedder, keys)
    finally:
        await engine.dispose()


# 查询向量只生成一次，所有策略使用同一份结果。缓存不包含题目、答案和来源标注。
async def prepare(data: Dataset, embedder: ArkEmbedder, *, cached_only: bool = False):
    sources = {s.source_key: s for s in read_sources()}
    plans, inputs = {}, {}
    for config in CONFIGS:
        docs, texts, snapshot = _plan(sources, config, embedder)
        plans[config] = (docs, snapshot)
        inputs.update(texts)
    vectors = await _existing(embedder, list(inputs))
    queries = {embedder.key(row["question"]): row["question"] for row in data.inputs()}
    print(
        f"{data.version} · {len(queries)} 开发题 · {len(inputs)} 种片段 · 数据库复用 {len(vectors)}",
        flush=True,
    )
    cache = OUTPUT / "vectors"
    cache.mkdir(parents=True, exist_ok=True)
    stats = {}
    for group, texts in (("documents", inputs), ("queries", queries)):
        missing = {}
        for key, value in texts.items():
            if key in vectors:
                continue
            path = cache / key
            if path.exists():
                vectors[key] = json.loads(path.read_text(encoding="utf8"))
            else:
                missing[key] = value
        if cached_only and missing:
            raise ValueError(f"缺少 {len(missing)} 个 {group} 向量，离线模式不会请求方舟")
        usage = EmbeddingUsage()
        start = perf_counter()
        try:
            if missing:
                new = await embedder.embed_many(missing, usage)
                for key, vector in new.items():
                    (cache / key).write_text(json.dumps(vector), encoding="utf8")
                vectors.update(new)
        finally:
            stats[group] = {**asdict(usage), "seconds": round(perf_counter() - start, 3)}
            print(group, stats[group], flush=True)
    return plans, vectors, stats
