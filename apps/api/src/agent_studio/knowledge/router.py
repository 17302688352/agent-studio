"""知识库管理与检索调试。索引构建由导入服务独占事务边界。"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.config import ArkSettings
from agent_studio.database import get_session
from agent_studio.exceptions import ModelConfigError
from agent_studio.knowledge.embedding import ArkEmbedder
from agent_studio.knowledge.ingest import (
    BuildResult,
    KnowledgeIngestor,
    RevisionConflict,
    Source,
    current_index,
)
from agent_studio.knowledge.models import KnowledgeBase as Base
from agent_studio.knowledge.models import KnowledgeChunk as Chunk
from agent_studio.knowledge.models import KnowledgeDocument as Doc
from agent_studio.knowledge.models import KnowledgeIndex as Index
from agent_studio.knowledge.ranking import ArkReranker
from agent_studio.knowledge.retrieval import passage, passage_columns, search
from agent_studio.knowledge.schemas import (
    BaseDetail,
    BaseSummary,
    BaseWrite,
    DocumentDetail,
    DocumentSummary,
    DocumentWrite,
    SearchQuery,
    SearchResult,
)

router = APIRouter(prefix="/api/knowledge-bases", tags=["Knowledge"])
Session = Annotated[AsyncSession, Depends(get_session)]
Revision = Annotated[int, Query(ge=0)]


# 仅首次需要嵌入时读取配置。单事件循环内初始化不含 await，共享限流器与同库写锁。
def _ingestor(request: Request) -> KnowledgeIngestor:
    state = request.app.state
    if state.knowledge_ingestor is None:
        try:
            embedder = ArkEmbedder(state.embedding_client, ArkSettings())
        except ValidationError:
            raise ModelConfigError("向量模型配置不完整") from None
        state.knowledge_ingestor = KnowledgeIngestor(state.session_factory, embedder)
    return state.knowledge_ingestor


# 先取每个库的最新索引，计数只看该索引，不累加历史快照。
def _summaries():
    latest = (
        select(Index.id)
        .where(Index.base_id == Base.id)
        .order_by(Index.revision.desc())
        .limit(1)
        .correlate(Base)
        .scalar_subquery()
    )
    return (
        select(
            Base.id,
            Base.name,
            Base.description,
            func.coalesce(Index.revision, 0).label("revision"),
            Index.created_at.label("indexed_at"),
            Index.id.label("index_id"),
            Index.strategy,
            Index.chunk_size,
            Index.chunk_overlap,
            Index.embedding_model,
            Index.dimensions,
            select(func.count(Doc.id))
            .where(Doc.index_id == Index.id)
            .scalar_subquery()
            .label("documents"),
            select(func.count(Chunk.id))
            .where(Chunk.index_id == Index.id)
            .scalar_subquery()
            .label("chunks"),
        )
        .outerjoin(Index, Index.id == latest)
        .where(Base.deleted_at.is_(None))
    )


@router.get("", summary="列出知识库与当前索引")
async def list_bases(session: Session) -> list[BaseSummary]:
    rows = await session.execute(_summaries().order_by(Base.created_at.desc(), Base.id))
    return [BaseSummary(**row) for row in rows.mappings()]


@router.post("", status_code=201, summary="创建知识库")
async def create_base(body: BaseWrite, session: Session) -> BaseSummary:
    async with session.begin():
        base_id = await session.scalar(insert(Base).values(**body.model_dump()).returning(Base.id))
        return BaseSummary(
            id=base_id, **body.model_dump(), revision=0, indexed_at=None, documents=0, chunks=0
        )


@router.put("/{base_id}", status_code=204, summary="修改知识库名称与描述")
async def edit_base(base_id: UUID, body: BaseWrite, session: Session):
    async with session.begin():
        changed = await session.scalar(
            update(Base)
            .where(Base.id == base_id, Base.deleted_at.is_(None))
            .values(**body.model_dump())
            .returning(Base.id)
        )
        if not changed:
            raise HTTPException(404, "知识库不存在或已删除")


@router.delete("/{base_id}", status_code=204, summary="删除知识库并保留历史快照")
async def delete_base(base_id: UUID, revision: Revision, session: Session):
    async with session.begin():
        index = await current_index(session, base_id, lock=True)
        if (index.revision if index else 0) != revision:
            raise RevisionConflict("索引已更新，请刷新后确认删除")
        await session.execute(update(Base).where(Base.id == base_id).values(deleted_at=func.now()))


@router.get("/{base_id}", summary="读取知识库及当前文档")
async def get_base(base_id: UUID, session: Session) -> BaseDetail:
    row = (await session.execute(_summaries().where(Base.id == base_id))).mappings().first()
    if not row:
        raise HTTPException(404, "知识库不存在或已删除")
    stmt = (
        select(
            Doc.id,
            Doc.source_key,
            Doc.title,
            Doc.source_version,
            Doc.source_url,
            Doc.source_updated_at,
            Doc.line_count,
            func.count(Chunk.id).label("chunks"),
        )
        .outerjoin(Chunk, Chunk.document_id == Doc.id)
        .where(Doc.index_id == row.index_id)
        .group_by(Doc.id)
        .order_by(Doc.source_key)
    )
    files = [DocumentSummary(**d) for d in (await session.execute(stmt)).mappings()]
    return BaseDetail(**row, files=files)


# 文档 ID 固定在一次构建上，即使期间产生新版本，旧命中仍能追到旧原文。
@router.get("/{base_id}/documents/{document_id}", summary="查看指定快照原文与引用")
async def read_document(base_id: UUID, document_id: UUID, session: Session) -> DocumentDetail:
    stmt = (
        select(Doc.content, Index.revision)
        .join(Index, Index.id == Doc.index_id)
        .join(Base, Base.id == Index.base_id)
        .where(Doc.id == document_id, Base.id == base_id, Base.deleted_at.is_(None))
    )
    doc = (await session.execute(stmt)).first()
    if not doc:
        raise HTTPException(404, "文档不存在或知识库已删除")
    chunks = await session.execute(
        select(*passage_columns).where(Chunk.document_id == document_id).order_by(Chunk.ordinal)
    )
    return DocumentDetail(
        revision=doc.revision, content=doc.content, passages=[passage(row) for row in chunks]
    )


@router.put("/{base_id}/documents", summary="按来源标识导入或替换 Markdown")
async def save_document(base_id: UUID, body: DocumentWrite, request: Request) -> BuildResult:
    try:
        source = Source(**body.model_dump(exclude={"expected_revision"}))
        return await _ingestor(request).apply(
            base_id, expected_revision=body.expected_revision, upserts=(source,)
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/{base_id}/documents", summary="从下一版索引移除指定来源")
async def remove_document(
    base_id: UUID,
    source_key: Annotated[str, Query(min_length=1, max_length=256)],
    revision: Revision,
    request: Request,
) -> BuildResult:
    try:
        return await _ingestor(request).apply(base_id, expected_revision=revision, remove=(source_key,))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{base_id}/search", summary="调试关键词、向量或混合检索与重排")
async def search_base(base_id: UUID, body: SearchQuery, request: Request) -> SearchResult:
    state = request.app.state
    embedder = _ingestor(request).embedder if body.mode != "keyword" else None
    reranker = ArkReranker(state.embedding_client, ArkSettings()) if body.rerank else None
    return await search(state.session_factory, base_id, body, embedder, reranker=reranker)
