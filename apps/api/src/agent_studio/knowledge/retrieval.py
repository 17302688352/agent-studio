"""按索引版本检索，只为问题生成一次向量。"""

from time import perf_counter
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent_studio.knowledge.bindings import TurnScope
from agent_studio.knowledge.embedding import ArkEmbedder, EmbeddingUsage
from agent_studio.knowledge.ingest import RevisionConflict, current_index
from agent_studio.knowledge.keywords import BM25
from agent_studio.knowledge.models import KnowledgeChunk as Chunk
from agent_studio.knowledge.models import KnowledgeDocument as Doc
from agent_studio.knowledge.ranking import ArkReranker, hybrid_rank
from agent_studio.knowledge.schemas import (
    HybridTrace,
    Passage,
    SearchHit,
    SearchQuery,
    SearchResult,
)

# 只取引用所需列，向量留在 PostgreSQL 内参与计算。
passage_columns = (
    Chunk.id,
    Chunk.ordinal,
    Chunk.heading_path,
    Chunk.content,
    Chunk.source_lines,
)


def passage(row) -> Passage:
    return Passage(
        id=row.id,
        ordinal=row.ordinal,
        heading_path=row.heading_path,
        content=row.content,
        lines=[(r.lower, r.upper - 1) for r in row.source_lines],
    )


def _hit(row, score: float) -> SearchHit:
    return SearchHit(
        **passage(row).model_dump(),
        document_id=row.document_id,
        title=row.title,
        source_key=row.source_key,
        source_url=row.source_url,
        source_version=row.source_version,
        score=score,
    )


# 关键词和向量共享候选范围，外层只读取命中片段的引用信息。
def candidates_for(index_id: UUID, source_version: str | None = None):
    stmt = (
        select(
            *passage_columns,
            Chunk.document_id,
            Doc.title,
            Doc.source_key,
            Doc.source_version,
            Doc.source_url,
        )
        .join(Doc, Doc.id == Chunk.document_id)
        .where(Chunk.index_id == index_id)
    )
    if source_version:
        stmt = stmt.where(Doc.source_version == source_version)
    return stmt


# 精确路径用原列。近似路径保留裸距离升序和 LIMIT，让规划器可以选中部分表达式索引。
def vector_statement(
    index_id: UUID,
    vector: list[float],
    k: int,
    source_version: str | None = None,
    *,
    approximate: bool = False,
):
    candidates = candidates_for(index_id, source_version)
    tie = (Doc.source_key, Chunk.ordinal)
    if not approximate:
        distance = Chunk.embedding.cosine_distance(vector)
        return (
            candidates.add_columns(distance.label("distance"))
            .order_by(distance, *tie)
            .limit(k)
        )

    if len(vector) != 1024:
        raise ValueError("HNSW 索引仅支持 1024 维")
    distance = Chunk.embedding.cast(VECTOR(1024)).cosine_distance(vector)
    nearest = select(Chunk.id, distance.label("distance")).where(
        Chunk.index_id == index_id, Chunk.dimensions == literal_column("1024")
    )
    if source_version:
        nearest = nearest.where(
            Chunk.document_id.in_(
                select(Doc.id).where(
                    Doc.index_id == index_id, Doc.source_version == source_version
                )
            )
        )
    # 多取少量候选再做同分排序，避免在图搜索的 ORDER BY 内额外添加排序键。
    pool = nearest.order_by(distance).limit(2 * k).subquery()
    return (
        candidates.join(pool, pool.c.id == Chunk.id)
        .add_columns(pool.c.distance)
        .order_by(pool.c.distance, *tie)
        .limit(k)
    )


# HNSW 先走图再过滤库和版本。只在当前事务中允许继续扫描，避免污染连接池。
async def enable_iterative_scan(session: AsyncSession) -> None:
    await session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))


# 两种方法共用版本过滤和稳定的同分顺序，便于逐条比较证据。
async def search(
    sessions: async_sessionmaker[AsyncSession],
    base_id: UUID,
    body: SearchQuery,
    embedder: ArkEmbedder | None = None,
    *,
    reranker: ArkReranker | None = None,
) -> SearchResult:
    return await _search(
        sessions, base_id, body, embedder, scope=None, reranker=reranker
    )


# 运行面独立入口。作用域由执行器生成，禁止回退到管理检索。
async def search_for_turn(
    sessions: async_sessionmaker[AsyncSession],
    scope: TurnScope,
    base_id: UUID,
    body: SearchQuery,
    embedder: ArkEmbedder | None = None,
    *,
    reranker: ArkReranker | None = None,
) -> SearchResult:
    if not isinstance(scope, TurnScope):
        raise TypeError("检索需要有效的 TurnScope")
    return await _search(
        sessions, base_id, body, embedder, scope=scope, reranker=reranker
    )


async def _search(
    sessions: async_sessionmaker[AsyncSession],
    base_id: UUID,
    body: SearchQuery,
    embedder: ArkEmbedder | None,
    *,
    scope: TurnScope | None,
    reranker: ArkReranker | None,
) -> SearchResult:
    start = perf_counter()
    usage = EmbeddingUsage()

    hybrid = body.mode == "hybrid"
    trace = (
        HybridTrace(rerank_status="skipped" if body.rerank else "off")
        if hybrid
        else None
    )
    limit = max(20, body.top_k * 2) if hybrid else body.top_k

    def result(hits: list[SearchHit]) -> SearchResult:
        return SearchResult(
            revision=body.expected_revision,
            mode=body.mode,
            hybrid=trace,
            usage=usage,
            elapsed_ms=round((perf_counter() - start) * 1000),
            hits=hits,
        )

    async with sessions() as session:
        index = (
            await scope.resolve(session, base_id)
            if scope
            else await current_index(session, base_id)
        )
        if (index.revision if index else 0) != body.expected_revision:
            raise RevisionConflict("索引已更新，请刷新后再检索")
        if not index:
            return result([])
        candidates = candidates_for(index.id, body.source_version)
        tie = (Doc.source_key, Chunk.ordinal)
        if body.mode == "keyword":
            rows = (await session.execute(candidates.order_by(*tie))).all()
        elif not await session.scalar(candidates.exists().select()):
            return result([])

    if body.mode == "keyword":
        return result(keyword_hits(rows, body.query, limit))

    # 此时没有连接或行锁。不同模型生成的向量即使维度相同也不能混用。
    if not embedder or (index.embedding_model, index.dimensions) != (
        embedder.model,
        embedder.dimensions,
    ):
        raise RevisionConflict("向量模型与索引不一致，请检查模型配置")
    key = embedder.key(body.query)
    vector = (await embedder.embed_many({key: body.query}, usage))[key]

    # 每次等待外部模型后，在新事务复核授权、取消与索引，不允许降级绕过权限。
    async def recheck(session: AsyncSession) -> None:
        latest = (
            await scope.resolve(session, base_id)
            if scope
            else await current_index(session, base_id)
        )
        if not latest or latest.id != index.id:
            raise RevisionConflict("检索期间索引已更新，请刷新后重试")

    async with sessions() as session:
        await recheck(session)
        if hybrid:
            lexical = (await session.execute(candidates.order_by(*tie))).all()
        approximate = body.prefer_hnsw and index.dimensions == 1024
        if approximate:
            await enable_iterative_scan(session)
        rows = await session.execute(
            vector_statement(
                index.id, vector, limit, body.source_version, approximate=approximate
            )
        )
        vectors = [_hit(row, 1 - float(row.distance)) for row in rows]

    if not hybrid:
        return result(vectors)
    keywords = keyword_hits(lexical, body.query, limit)
    hits, trace = await hybrid_rank(body, keywords, vectors, reranker)
    if trace.rerank_size:
        async with sessions() as session:
            await recheck(session)
    return result(hits)


def keyword_hits(rows, query: str, limit: int) -> list[SearchHit]:
    ranked = BM25(row.content for row in rows).rank(query)
    return [_hit(rows[i], score) for i, score in ranked[:limit]]
