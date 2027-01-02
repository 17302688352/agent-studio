"""知识库按索引版本保存完整文档与向量快照，查询先锁定一个 index_id。"""

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, INT4MULTIRANGE, Range
from sqlalchemy.orm import Mapped, mapped_column

from agent_studio.database import Base


class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (CheckConstraint("btrim(name) <> ''", name="ck_knowledge_base_name"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeGrant(Base):
    """每次新授权都有独立 ID，撤销后重绑不能恢复旧 Turn 的访问权。"""

    __tablename__ = "agent_knowledge_grants"
    __table_args__ = (UniqueConstraint("agent_id", "base_id", name="uq_agent_knowledge_base"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    agent_id: Mapped[UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"))
    base_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_bases.id"))


# 一次构建与全部下级数据在同一事务提交。不同切分或向量模型各用独立版本。
class KnowledgeIndex(Base):
    __tablename__ = "knowledge_indexes"
    __table_args__ = (
        UniqueConstraint("base_id", "revision", name="uq_knowledge_index_revision"),
        UniqueConstraint("id", "dimensions", name="uq_knowledge_index_dimensions"),
        CheckConstraint("revision > 0", name="ck_knowledge_index_revision"),
        CheckConstraint("strategy IN ('fixed', 'heading')", name="ck_knowledge_index_strategy"),
        CheckConstraint(
            "chunk_overlap >= 0 AND chunk_overlap < chunk_size", name="ck_knowledge_index_window"
        ),
        CheckConstraint(
            "dimensions > 0 AND btrim(embedding_model) <> ''", name="ck_knowledge_index_model"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    base_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_bases.id"))
    revision: Mapped[int]
    strategy: Mapped[str] = mapped_column(String(16))
    chunk_size: Mapped[int]
    chunk_overlap: Mapped[int]
    embedding_model: Mapped[str] = mapped_column(String(160))
    dimensions: Mapped[int]
    # 旧版缺少可验证的输入摘要，不能当作本次构建的幂等命中。
    snapshot_digest: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# source_key 对应稳定的来源标识。标题、适用版本和固定链接均随原文一起保留。
class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        UniqueConstraint("index_id", "source_key", name="uq_knowledge_document_source"),
        UniqueConstraint("index_id", "id", "line_count", name="uq_knowledge_document_scope"),
        CheckConstraint(
            "btrim(source_key) <> '' AND btrim(title) <> ''", name="ck_knowledge_document_source"
        ),
        CheckConstraint(
            "sha256 = encode(sha256(convert_to(content, 'UTF8')), 'hex')",
            name="ck_knowledge_document_digest",
        ),
        # 与原文的 LF、CRLF、CR 行尾对齐，尾换行不额外产生一行。
        CheckConstraint(
            r"content <> '' AND line_count = regexp_count(content, '\r\n?|\n') + "
            "CASE WHEN right(content, 1) IN (chr(10), chr(13)) THEN 0 ELSE 1 END",
            name="ck_knowledge_document_content",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    index_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_indexes.id"))
    source_key: Mapped[str] = mapped_column(String(256))
    title: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    source_version: Mapped[str | None] = mapped_column(String(100))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    line_count: Mapped[int]


# 两个复合外键保证片段的文档、行数及向量维度都属于同一个索引。
class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["index_id", "dimensions"],
            ["knowledge_indexes.id", "knowledge_indexes.dimensions"],
            name="fk_knowledge_chunk_index",
        ),
        ForeignKeyConstraint(
            ["index_id", "document_id", "line_count"],
            [
                "knowledge_documents.index_id",
                "knowledge_documents.id",
                "knowledge_documents.line_count",
            ],
            name="fk_knowledge_chunk_document",
        ),
        UniqueConstraint("document_id", "ordinal", name="uq_knowledge_chunk_ordinal"),
        CheckConstraint("ordinal >= 0 AND btrim(content) <> ''", name="ck_knowledge_chunk_content"),
        CheckConstraint(
            "NOT isempty(source_lines) AND source_lines <@ int4multirange(int4range(1, line_count, '[]'))",
            name="ck_knowledge_chunk_lines",
        ),
        CheckConstraint(
            "vector_dims(embedding) = dimensions AND vector_norm(embedding) > 0",
            name="ck_knowledge_chunk_embedding",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    index_id: Mapped[UUID] = mapped_column(index=True)
    document_id: Mapped[UUID]
    ordinal: Mapped[int]
    heading_path: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    content: Mapped[str] = mapped_column(Text)
    line_count: Mapped[int]
    # 使用原文的 1 基行号。清洗跳过的行不在范围内，例如第 3、5 行分别存 [3,4)、[5,6)。
    source_lines: Mapped[list[Range[int]]] = mapped_column(INT4MULTIRANGE)
    dimensions: Mapped[int]
    embedding: Mapped[list[float]] = mapped_column(VECTOR())
    embedding_key: Mapped[str | None] = mapped_column(String(64), index=True)


# 原列支持不同维度。只为 1024 维建立余弦图索引，查询必须使用同一表达式。
Index(
    "ix_knowledge_chunks_cosine_1024",
    KnowledgeChunk.embedding.cast(VECTOR(1024)).label("embedding_1024"),
    postgresql_using="hnsw",
    postgresql_ops={"embedding_1024": "vector_cosine_ops"},
    postgresql_where=KnowledgeChunk.dimensions == 1024,
    postgresql_with={"m": 16, "ef_construction": 64},
)
