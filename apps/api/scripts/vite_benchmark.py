"""固定 D12 开发集，比较 BM25、精确向量与真实 HNSW。只写会话临时表。"""

import argparse
import asyncio
import json
import re
from dataclasses import asdict
from math import ceil
from statistics import mean
from time import perf_counter
from uuid import UUID

import httpx2
from agent_studio.config import ArkSettings
from agent_studio.database import build_app_engine, build_session_factory
from agent_studio.knowledge.embedding import ArkEmbedder
from agent_studio.knowledge.ingest import _write
from agent_studio.knowledge.keywords import BM25
from agent_studio.knowledge.markdown import clean_markdown
from agent_studio.knowledge.models import KnowledgeBase, KnowledgeIndex
from agent_studio.knowledge.retrieval import (
    candidates_for,
    enable_iterative_scan,
    vector_statement,
)
from scripts.vite_dataset import load_dataset
from scripts.vite_metrics import KS, agreement, grade, summarize
from scripts.vite_vectors import OUTPUT, prepare
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncSession

K = max(KS)
METHODS = {"bm25": None, "exact": None, "hnsw10": 10, "hnsw40": 40, "hnsw100": 100, "version": None}


# 诊断假设：只在用户明确说出唯一 Vite 主版本时预过滤，不读标注版本，也不改在线默认值。
def explicit_version(question: str) -> str | None:
    match = re.search(r"vite\s*v?([567])(?!\d)", question, re.IGNORECASE)
    if match and len(set(re.findall(r"(?<!\d)[567](?!\d)", question))) == 1:
        return match[1] + ".0.0"
    return None


# 从迁移后的表复制结构与索引，不复制其他知识库数据。结束时回滚，下一种切分重新建图。
async def fixture(session: AsyncSession, config, plan, vectors, embedder):
    docs, snapshot = plan
    for table in ("knowledge_bases", "knowledge_indexes", "knowledge_documents", "knowledge_chunks"):
        await session.execute(
            text(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL) ON COMMIT DROP")
        )
        if not await session.scalar(text(f"SELECT '{table}'::regclass = 'pg_temp.{table}'::regclass")):
            raise RuntimeError("未切到临时表")
    base_id = await session.scalar(
        insert(KnowledgeBase).values(name="Vite benchmark").returning(KnowledgeBase.id)
    )
    index = KnowledgeIndex(
        base_id=base_id,
        revision=1,
        embedding_model=embedder.model,
        dimensions=embedder.dimensions,
        snapshot_digest=snapshot,
        **asdict(config),
    )
    await _write(session, index, docs, vectors)
    await session.execute(text("ANALYZE pg_temp.knowledge_chunks, pg_temp.knowledge_documents"))
    name = await session.scalar(
        text("""
        SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
        JOIN pg_am am ON am.oid=c.relam WHERE i.indrelid='pg_temp.knowledge_chunks'::regclass
        AND am.amname='hnsw' AND i.indisvalid
    """)
    )
    if not name:
        raise RuntimeError("请先升级到包含 HNSW 的数据库迁移")
    await session.execute(text("SET LOCAL jit = off"))
    await session.execute(text("SET LOCAL plan_cache_mode = force_custom_plan"))
    await enable_iterative_scan(session)
    return index.id, name


# 只保留计划节点、索引名及行数，原始计划中的查询向量不进入报告。
async def explain(session, stmt):
    sql = str(stmt.compile(dialect=session.bind.dialect, compile_kwargs={"literal_binds": True}))
    info = (await session.scalar(text("EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + sql)))[0]

    def nodes(node):
        yield {
            k: node[k]
            for k in ("Node Type", "Index Name", "Actual Rows", "Rows Removed by Filter")
            if k in node
        }
        for child in node.get("Plans", []):
            yield from nodes(child)

    return list(nodes(info["Plan"]))


# 计时包含本地数据库往返、结果读取或 BM25 计算。模型、EXPLAIN、评测打分独立于计时。
async def measure(session, index_id: UUID, name, queries, method, repeats):
    ef = METHODS[method]
    # 仅实验中压低显式排序的优先级。业务请求让规划器按成本选择。
    await session.execute(text("SET LOCAL enable_sort = " + ("off" if ef else "on")))
    if ef:
        await session.execute(text(f"SET LOCAL hnsw.ef_search = {ef}"))
    times, rankings = [], {}
    sample = []
    for qid, (question, vector) in queries.items():
        if method == "bm25":
            stmt = candidates_for(index_id).order_by("source_key", "ordinal")
        else:
            version = explicit_version(question) if method == "version" else None
            stmt = vector_statement(index_id, vector, K, source_version=version, approximate=bool(ef))
            nodes = await explain(session, stmt)
            if any(n.get("Index Name") == name for n in nodes) != bool(ef):
                raise RuntimeError(f"{method} 实际计划不符，拒绝标为该方法 {nodes}")
            if not sample:
                sample = nodes
        for attempt in range(repeats + 1):
            start = perf_counter()
            if method == "bm25":
                rows = (await session.execute(stmt)).all()
                ranked = BM25(r.content for r in rows).rank(question)
                hits = [((rows[i].source_key, rows[i].ordinal), score) for i, score in ranked[:K]]
            else:
                rows = (await session.execute(stmt)).all()
                hits = [((r.source_key, r.ordinal), float(r.distance)) for r in rows]
            if attempt:
                times.append(1000 * (perf_counter() - start))
        if method == "version" and version and any(r.source_version != version for r in rows):
            raise RuntimeError("文档版本隔离失效")
        rankings[qid] = hits
    times.sort()
    latency = {
        "p50": round(times[ceil(len(times) * 0.5) - 1], 3),
        "p95": round(times[ceil(len(times) * 0.95) - 1], 3),
    }
    return rankings, latency, sample


# 先检索全部开发题，再根据标注打分。无答案题仅记录返回候选的次数。
def evaluate(data, sources, raw, docs, spans, ranked, exact):
    details, values, agreements = {}, [], []
    empty_with_hits = 0
    for qid, hits in ranked.items():
        q = data.dev[qid]
        row = {"hits": hits}
        if q.claims:
            row["scores"] = grade(q, hits, spans, docs, sources, raw)
            values.append(row["scores"])
        else:
            empty_with_hits += bool(hits)
        if exact is not None:
            row["ann"] = agreement(exact[qid], hits)
            agreements.append(row["ann"])
        details[qid] = row
    ann = (
        {key: mean(a[key] for a in agreements) for key in ("id_recall", "tie_recall")}
        if agreements
        else None
    )
    return {
        "metrics": summarize(values),
        "ann": ann,
        "unanswerable_with_candidates": empty_with_hits,
        "details": details,
    }


async def main(args):
    data, sources, raw = load_dataset()
    async with httpx2.AsyncClient() as client:
        embedder = ArkEmbedder(client, ArkSettings())
        plans, vectors, usage = await prepare(data, embedder, cached_only=args.cached_only)
    queries = {q.id: (q.question, vectors[embedder.key(q.question)]) for q in data.dev.values()}
    report = {
        "dataset": data.version,
        "model": embedder.model,
        "dimensions": embedder.dimensions,
        "usage": usage,
        "repeats": args.repeats,
        "results": {},
    }
    engine = build_app_engine()
    try:
        for config, plan in plans.items():
            documents, snapshot = plan
            docs = {d.source.source_key: clean_markdown(d.source.content) for d in documents}
            spans = {
                (d.source.source_key, c.ordinal): (c.start, c.end)
                for d in documents
                for c, _ in d.chunks
            }
            group = {"config": asdict(config), "digest": snapshot, "chunks": len(spans), "methods": {}}
            report["results"][config.strategy] = group
            async with build_session_factory(engine)() as session:
                index_id, name = await fixture(session, config, plan, vectors, embedder)
                sample = next(iter(queries.values()))[1]
                group["default_plan"] = await explain(
                    session, vector_statement(index_id, sample, K, approximate=True)
                )
                print(
                    config.strategy,
                    len(spans),
                    "默认使用图索引",
                    any(n.get("Index Name") == name for n in group["default_plan"]),
                )
                exact = None
                for method, ef in METHODS.items():
                    hits, latency, nodes = await measure(
                        session, index_id, name, queries, method, args.repeats
                    )
                    result = evaluate(
                        data, sources, raw, docs, spans, hits, exact if ef else None
                    )
                    group["methods"][method] = {**result, "ms": latency, "plan": nodes}
                    if method == "exact":
                        exact = hits
                    last = result["metrics"][K]
                    misses = [
                        qid
                        for qid, row in result["details"].items()
                        if "scores" in row and row["scores"][K]["recall"] < 1
                    ]
                    print(
                        f"{method:8} Recall@{K} {last['recall']:.2%} · MRR@{K} {last['mrr']:.4f} · "
                        f"完整 {last['all']} · p50/p95 {latency['p50']}/{latency['p95']} ms",
                        result["ann"] or "",
                        flush=True,
                    )
                    if not ef:
                        print("缺证据", ", ".join(misses) or "无")
                await session.rollback()
    finally:
        await engine.dispose()
    dest = OUTPUT / "dev-results.json"
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached-only", action="store_true", help="向量未缓存时直接退出")
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    asyncio.run(main(parser.parse_args()))
