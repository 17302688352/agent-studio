"""固定 D13 标题切分和查询向量，逐步对照版本、融合和方舟重排。"""

import argparse
import asyncio
import json
from math import ceil
from time import perf_counter

import httpx2
from agent_studio.config import ArkSettings
from agent_studio.database import build_app_engine, build_session_factory
from agent_studio.knowledge.embedding import ArkEmbedder
from agent_studio.knowledge.ingest import current_index
from agent_studio.knowledge.markdown import clean_markdown
from agent_studio.knowledge.models import KnowledgeBase
from agent_studio.knowledge.ranking import RRF_K, ArkReranker, distinct, pack
from agent_studio.knowledge.retrieval import search
from agent_studio.knowledge.schemas import HybridTrace, SearchQuery
from scripts.vite_benchmark import K, evaluate, explicit_version
from scripts.vite_dataset import load_dataset
from scripts.vite_import import NAME
from scripts.vite_vectors import OUTPUT, prepare
from sqlalchemy import select


# 和 D13 一样，计时排除向量生成。缓存未命中直接失败，不允许实验中更换模型。
class CachedQueries(ArkEmbedder):
    async def embed_many(self, inputs, usage):
        return {key: self.vectors[key] for key in inputs}


def latency(times):
    ordered = sorted(times)
    return {
        f"p{p}": round(ordered[ceil(len(times) * p / 100) - 1], 2) for p in (50, 95)
    }


# 正式检索入口只接收问题和显式筛选条件。每种方法均覆盖同一批问题。
async def measure(
    sessions, base_id, revision, queries, embedder, reranker, mode, filtered
):
    rankings, traces, times = {}, {}, []
    for qid, question in queries.items():
        version = explicit_version(question) if filtered else None
        vector_control = mode == "vector" and reranker is not None
        body = SearchQuery(
            query=question,
            mode=mode,
            expected_revision=revision,
            source_version=version,
            top_k=20 if vector_control else K,
            rerank=reranker is not None and not vector_control,
        )
        start = perf_counter()
        result = await search(sessions, base_id, body, embedder, reranker=reranker)
        # 消融对照，保留向量榜前 12 的原始顺序，使用相同模型、提示词和预算。
        if vector_control:
            trace = HybridTrace(vector_count=len(result.hits))
            candidates = distinct(result.hits)
            trace.duplicates = len(result.hits) - len(candidates)
            for i, hit in enumerate(result.hits, 1):
                hit.vector_rank = i
            head = await reranker.rank(question, candidates[:12], trace)
            result.hits = pack(
                head + candidates[12:], body.model_copy(update={"top_k": K}), trace
            )
            result.hybrid = trace
        ms = round(1000 * (perf_counter() - start), 3)
        times.append(ms)
        if version and any(h.source_version != version for h in result.hits):
            raise RuntimeError("过滤条件失效")
        rankings[qid] = [((h.source_key, h.ordinal), h.score) for h in result.hits]
        traces[qid] = {
            "version": version,
            "ms": ms,
            "hybrid": result.hybrid.model_dump() if result.hybrid else None,
            "ranks": [
                [h.keyword_rank, h.vector_rank, h.rrf_rank, h.rerank_rank]
                for h in result.hits
            ],
        }
    return rankings, traces, latency(times)


async def main(args):
    live = args.live_rerank or args.vector_control
    data, sources, raw = load_dataset()
    settings = ArkSettings()
    async with httpx2.AsyncClient() as client:
        emb = CachedQueries(client, settings)
        plans, emb.vectors, usage = await prepare(data, emb, cached_only=True)
        documents, digest = next(
            plan for c, plan in plans.items() if c.strategy == "heading"
        )
        docs = {
            d.source.source_key: clean_markdown(d.source.content) for d in documents
        }
        spans = {
            (d.source.source_key, c.ordinal): (c.start, c.end)
            for d in documents
            for c, _ in d.chunks
        }
        queries = {q.id: q.question for q in data.dev.values()}
        engine = build_app_engine()
        sessions = build_session_factory(engine)
        try:
            async with sessions() as db:
                base_id = (
                    await db.scalars(
                        select(KnowledgeBase.id).where(
                            KnowledgeBase.name == NAME,
                            KnowledgeBase.deleted_at.is_(None),
                        )
                    )
                ).one()
                index = await current_index(db, base_id)
                if not index or index.snapshot_digest != digest:
                    raise RuntimeError("当前库与开发集标题切分指纹不一致，停止评测")
                revision = index.revision
            methods = {
                "bm25": ("keyword", False, None),
                "exact": ("vector", False, None),
                "rrf": ("hybrid", False, None),
                "bm25_version": ("keyword", True, None),
                "exact_version": ("vector", True, None),
                "rrf_version": ("hybrid", True, None),
            }
            if args.vector_control:
                methods = {
                    "vector_rerank_version": (
                        "vector",
                        True,
                        ArkReranker(client, settings),
                    )
                }
            elif live:
                methods["rerank_version"] = (
                    "hybrid",
                    True,
                    ArkReranker(client, settings),
                )
            results = {}
            report = {
                "dataset": data.version,
                "digest": digest,
                "revision": revision,
                "rrf_k": RRF_K,
                "embedding": emb.model,
                "usage": usage,
                "reranker": settings.model_id if live else None,
                "methods": results,
            }
            for name, (mode, filtered, reranker) in methods.items():
                hits, traces, ms = await measure(
                    sessions, base_id, revision, queries, emb, reranker, mode, filtered
                )
                graded = evaluate(data, sources, raw, docs, spans, hits, None)
                results[name] = {**graded, "traces": traces, "ms": ms}
                print(name, graded["metrics"][K], ms, flush=True)
                if reranker:
                    logs = [t["hybrid"] for t in traces.values()]
                    print(
                        "重排成功",
                        sum(h["rerank_status"] == "applied" for h in logs),
                        "降级",
                        sum(h["rerank_status"] == "fallback" for h in logs),
                        "已知 Token",
                        sum(h["rerank_tokens"] or 0 for h in logs),
                        "缺失用量",
                        sum(h["rerank_tokens"] is None for h in logs),
                    )
        finally:
            await engine.dispose()
    dest = OUTPUT / ("dev-hybrid-live.json" if live else "dev-hybrid.json")
    if args.vector_control:
        dest = OUTPUT / "dev-vector-control.json"
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--vector-control",
        action="store_true",
        help="仅运行纯向量加方舟重排消融，最多每题一次",
    )
    group.add_argument(
        "--live-rerank",
        action="store_true",
        help="额外向方舟发送开发题及候选原文，最多每题一次",
    )
    asyncio.run(main(parser.parse_args()))
