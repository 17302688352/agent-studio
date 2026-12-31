"""原文增删改合并为新索引。短事务读快照，事务外生成向量，最后原子提交。"""

import asyncio
import hashlib
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from itertools import batched
from typing import Literal
from uuid import UUID
from weakref import WeakValueDictionary

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent_studio.knowledge.chunking import Chunk, split_markdown
from agent_studio.knowledge.embedding import ArkEmbedder, EmbeddingUsage, digest
from agent_studio.knowledge.markdown import clean_markdown
from agent_studio.knowledge.models import (
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeIndex,
)


class KnowledgeNotFound(Exception):
    pass


class RevisionConflict(Exception):
    pass


@dataclass(frozen=True)
class Source:
    source_key: str
    title: str
    content: str
    source_url: str | None = None
    source_version: str | None = None
    source_updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.source_key.strip() or len(self.source_key) > 256 or not self.title.strip():
            raise ValueError("无效的文档标识或标题")
        if self.source_version is not None and len(self.source_version) > 100:
            raise ValueError("文档适用版本不能超过 100 个字符")
        if any(
            "\x00" in value
            for value in (
                self.source_key,
                self.title,
                self.content,
                self.source_url or "",
                self.source_version or "",
            )
        ):
            raise ValueError("文档包含数据库不支持的空字符")
        if self.source_updated_at is not None and self.source_updated_at.tzinfo is None:
            raise ValueError("来源更新时间必须包含时区")


@dataclass(frozen=True)
class SplitConfig:
    strategy: Literal["heading", "fixed"] = "heading"
    chunk_size: int = 500
    chunk_overlap: int = 0

    def __post_init__(self) -> None:
        if self.strategy not in ("heading", "fixed") or not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError("无效的切分参数")


@dataclass
class DocumentPlan:
    source: Source
    sha256: str
    line_count: int
    chunks: list[tuple[Chunk, str]]


@dataclass(frozen=True)
class BuildResult:
    index_id: UUID
    revision: int
    created: bool
    documents: int
    chunks: int
    unique_inputs: int
    cache_hits: int
    usage: EmbeddingUsage


# 用实际切分结果和原文元数据识别快照，文档到达顺序不影响幂等性。
def _plan(
    sources: dict[str, Source], config: SplitConfig, embedder: ArkEmbedder
) -> tuple[list[DocumentPlan], dict[str, str], str]:
    documents = []
    inputs = {}
    fingerprints = []
    for key in sorted(sources):
        source = sources[key]
        content = source.content
        sha = hashlib.sha256(content.encode()).hexdigest()
        normalized = content.replace("\r\n", "\n").replace("\r", "\n")
        count = normalized.count("\n") + int(not normalized.endswith("\n"))
        chunks = split_markdown(clean_markdown(content), **asdict(config))
        if not chunks:
            raise ValueError(f"{key} 清洗后没有可索引内容")
        parts = [(chunk, embedder.key(chunk.content)) for chunk in chunks]
        inputs.update((k, chunk.content) for chunk, k in parts)
        documents.append(DocumentPlan(source, sha, count, parts))
        updated = source.source_updated_at
        fingerprints.append(
            [
                key,
                sha,
                source.title,
                source.source_url,
                source.source_version,
                updated.astimezone(UTC).isoformat() if updated else None,
                [(k, chunk.heading_path, chunk.source_lines) for chunk, k in parts],
            ]
        )
    snapshot = digest([asdict(config), embedder.model, embedder.dimensions, fingerprints])
    return documents, inputs, snapshot


# READ COMMITTED 下先锁知识库，再单独读取最新版本，能看到等待期间提交的构建。
async def current_index(
    session: AsyncSession, base_id: UUID, *, lock: bool = False
) -> KnowledgeIndex | None:
    base = select(KnowledgeBase.id).where(
        KnowledgeBase.id == base_id, KnowledgeBase.deleted_at.is_(None)
    )
    if await session.scalar(base.with_for_update() if lock else base) is None:
        raise KnowledgeNotFound("知识库不存在或已删除")
    return await session.scalar(
        select(KnowledgeIndex)
        .where(KnowledgeIndex.base_id == base_id)
        .order_by(KnowledgeIndex.revision.desc())
        .limit(1)
    )


async def _read_sources(session: AsyncSession, index_id: UUID) -> dict[str, Source]:
    rows = await session.scalars(
        select(KnowledgeDocument).where(KnowledgeDocument.index_id == index_id)
    )
    return {
        d.source_key: Source(
            d.source_key, d.title, d.content, d.source_url, d.source_version, d.source_updated_at
        )
        for d in rows
    }


# 同库的历史索引也可复用。先按库、模型和维度隔离，再按完整输入键取最近的向量。
async def _cached(
    session: AsyncSession, base_id: UUID, embedder: ArkEmbedder, keys: list[str]
) -> dict[str, list[float]]:
    vectors = {}
    for batch in batched(keys, 512):
        stmt = (
            select(KnowledgeChunk.embedding_key, KnowledgeChunk.embedding)
            .join(KnowledgeIndex, KnowledgeChunk.index_id == KnowledgeIndex.id)
            .where(
                KnowledgeIndex.base_id == base_id,
                KnowledgeIndex.embedding_model == embedder.model,
                KnowledgeIndex.dimensions == embedder.dimensions,
                KnowledgeChunk.embedding_key.in_(batch),
            )
            .distinct(KnowledgeChunk.embedding_key)
            .order_by(KnowledgeChunk.embedding_key, KnowledgeIndex.revision.desc())
        )
        vectors.update((key, vector) for key, vector in await session.execute(stmt))
    return vectors


# 只写新版本。每批 INSERT 共用同一事务，任何一行失败都会撤销整个版本。
async def _write(
    session: AsyncSession,
    index: KnowledgeIndex,
    documents: list[DocumentPlan],
    vectors: dict[str, list[float]],
) -> None:
    session.add(index)
    await session.flush()
    for doc in documents:
        row = KnowledgeDocument(
            index_id=index.id, **asdict(doc.source), sha256=doc.sha256, line_count=doc.line_count
        )
        session.add(row)
        await session.flush()
        for batch in batched(doc.chunks, 100):
            await session.execute(
                insert(KnowledgeChunk),
                [
                    {
                        "index_id": index.id,
                        "document_id": row.id,
                        "ordinal": chunk.ordinal,
                        "heading_path": list(chunk.heading_path),
                        "content": chunk.content,
                        "line_count": doc.line_count,
                        "source_lines": [Range(a, b) for a, b in chunk.source_lines],
                        "dimensions": index.dimensions,
                        "embedding": vectors[key],
                        "embedding_key": key,
                    }
                    for chunk, key in batch
                ],
            )


class KnowledgeIngestor:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], embedder: ArkEmbedder):
        self.sessions = sessions
        self.embedder = embedder
        self._locks: WeakValueDictionary[UUID, asyncio.Lock] = WeakValueDictionary()

    # 同一实例内串行处理同库请求，避免重复付费。跨进程一致性依靠最后的数据库版本检查。
    async def apply(
        self,
        base_id: UUID,
        *,
        expected_revision: int,
        upserts: tuple[Source, ...] = (),
        remove: tuple[str, ...] = (),
        config: SplitConfig | None = None,
        usage: EmbeddingUsage | None = None,
    ) -> BuildResult:
        changes = {s.source_key: s for s in upserts}
        if (
            len(changes) != len(upserts)
            or len(set(remove)) != len(remove)
            or changes.keys() & set(remove)
        ):
            raise ValueError("同一来源不能重复声明或同时更新和删除")
        if not changes and not remove and not config:
            raise ValueError("请提供文档、删除项或切分配置")
        usage = usage or EmbeddingUsage()
        async with self._locks.setdefault(base_id, asyncio.Lock()):
            async with self.sessions() as session:
                previous = await current_index(session, base_id)
                sources = await _read_sources(session, previous.id) if previous else {}
            revision = previous.revision if previous else 0
            if config is None:
                config = (
                    SplitConfig(previous.strategy, previous.chunk_size, previous.chunk_overlap)
                    if previous
                    else SplitConfig()
                )
            sources.update(changes)
            for key in remove:
                sources.pop(key, None)
            if not previous and not sources:
                raise ValueError("首次构建需要有效文档")

            docs, inputs, snapshot = _plan(sources, config, self.embedder)
            unchanged = previous is not None and previous.snapshot_digest == snapshot
            if not unchanged and expected_revision != revision:
                raise RevisionConflict("知识库索引已变更，请刷新后重试")

            # 释放读连接后才发 HTTP。失败或取消时还未创建任何新版本。
            vectors = {}
            cache_hits = 0
            if not unchanged:
                async with self.sessions() as session:
                    vectors = await _cached(session, base_id, self.embedder, list(inputs))
                cache_hits = len(vectors)
                missing = {key: value for key, value in inputs.items() if key not in vectors}
                if missing:
                    vectors.update(await self.embedder.embed_many(missing, usage))

            async with self.sessions.begin() as session:
                current = await current_index(session, base_id, lock=True)
                created = current is None or current.snapshot_digest != snapshot
                if created:
                    if (current.revision if current else 0) != revision or unchanged:
                        raise RevisionConflict("构建期间索引已变更，请刷新后重试")
                    current = KnowledgeIndex(
                        base_id=base_id,
                        revision=revision + 1,
                        embedding_model=self.embedder.model,
                        dimensions=self.embedder.dimensions,
                        snapshot_digest=snapshot,
                        **asdict(config),
                    )
                    await _write(session, current, docs, vectors)
                return BuildResult(
                    current.id,
                    current.revision,
                    created,
                    len(docs),
                    sum(len(d.chunks) for d in docs),
                    len(inputs),
                    cache_hits,
                    usage,
                )
