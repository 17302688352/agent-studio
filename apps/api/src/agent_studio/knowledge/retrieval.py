"""按索引版本检索，只为问题生成一次向量。"""

from time import perf_counter
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent_studio.knowledge.embedding import ArkEmbedder, EmbeddingUsage
from agent_studio.knowledge.ingest import RevisionConflict, current_index
from agent_studio.knowledge.keywords import BM25
from agent_studio.knowledge.models import KnowledgeChunk as Chunk
from agent_studio.knowledge.models import KnowledgeDocument as Doc
from agent_studio.knowledge.schemas import Passage, SearchHit, SearchQuery, SearchResult

# 只取引用所需列，向量留在 PostgreSQL 内参与计算。
passage_columns = (Chunk.id, Chunk.ordinal, Chunk.heading_path, Chunk.content, Chunk.source_lines)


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


# 两种方法共用版本过滤和稳定的同分顺序，便于逐条比较证据。
async def search(
    sessions: async_sessionmaker[AsyncSession],
    base_id: UUID,
    body: SearchQuery,
    embedder: ArkEmbedder | None = None,
) -> SearchResult:
    start = perf_counter()
    usage = EmbeddingUsage()

    def result(hits: list[SearchHit]) -> SearchResult:
        return SearchResult(
            revision=body.expected_revision,
            mode=body.mode,
            usage=usage,
            elapsed_ms=round((perf_counter() - start) * 1000),
            hits=hits,
        )

    async with sessions() as session:
        index = await current_index(session, base_id)
        if (index.revision if index else 0) != body.expected_revision:
            raise RevisionConflict("索引已更新，请刷新后再检索")
        if not index:
            return result([])
        candidates = (
            select(
                *passage_columns,
                Chunk.document_id,
                Doc.title,
                Doc.source_key,
                Doc.source_version,
                Doc.source_url,
            )
            .join(Doc, Doc.id == Chunk.document_id)
            .where(Chunk.index_id == index.id)
        )
        if body.source_version:
            candidates = candidates.where(Doc.source_version == body.source_version)
        tie = (Doc.source_key, Chunk.ordinal)
        if body.mode == "keyword":
            rows = (await session.execute(candidates.order_by(*tie))).all()
        elif not await session.scalar(candidates.exists().select()):
            return result([])

    if body.mode == "keyword":
        ranked = BM25(row.content for row in rows).rank(body.query)
        return result([_hit(rows[i], score) for i, score in ranked[: body.top_k]])

    # 此时没有连接或行锁。不同模型生成的向量即使维度相同也不能混用。
    if not embedder or (index.embedding_model, index.dimensions) != (
        embedder.model,
        embedder.dimensions,
    ):
        raise RevisionConflict("向量模型与索引不一致，请检查模型配置")
    key = embedder.key(body.query)
    vector = (await embedder.embed_many({key: body.query}, usage))[key]
    distance = Chunk.embedding.cosine_distance(vector)
    async with sessions() as session:
        latest = await current_index(session, base_id)
        if not latest or latest.id != index.id:
            raise RevisionConflict("检索期间索引已更新，请刷新后重试")
        rows = await session.execute(
            candidates.add_columns(distance.label("distance"))
            .order_by(distance, *tie)
            .limit(body.top_k)
        )
        return result([_hit(row, 1 - float(row.distance)) for row in rows])
