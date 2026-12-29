"""create knowledge snapshots

Revision ID: 7e77a5bbe47b
Revises: 5857a002373b
Create Date: 2026-12-29 21:54:18.710567

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "7e77a5bbe47b"
down_revision: str | Sequence[str] | None = "5857a002373b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 扩展按数据库安装。开发库可能已在 D03 启用，隔离库和新库也要能独立升级。
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "knowledge_bases",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_knowledge_base_name"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "knowledge_indexes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("base_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("strategy", sa.String(length=16), nullable=False),
        sa.Column("chunk_size", sa.Integer(), nullable=False),
        sa.Column("chunk_overlap", sa.Integer(), nullable=False),
        sa.Column("embedding_model", sa.String(length=160), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "dimensions > 0 AND btrim(embedding_model) <> ''", name="ck_knowledge_index_model"
        ),
        sa.CheckConstraint("strategy IN ('fixed', 'heading')", name="ck_knowledge_index_strategy"),
        sa.CheckConstraint(
            "chunk_overlap >= 0 AND chunk_overlap < chunk_size", name="ck_knowledge_index_window"
        ),
        sa.CheckConstraint("revision > 0", name="ck_knowledge_index_revision"),
        sa.ForeignKeyConstraint(
            ["base_id"],
            ["knowledge_bases.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("base_id", "revision", name="uq_knowledge_index_revision"),
        sa.UniqueConstraint("id", "dimensions", name="uq_knowledge_index_dimensions"),
    )
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("index_id", sa.Uuid(), nullable=False),
        sa.Column("source_key", sa.String(length=256), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_version", sa.String(length=100), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "btrim(source_key) <> '' AND btrim(title) <> ''", name="ck_knowledge_document_source"
        ),
        sa.CheckConstraint(
            r"content <> '' AND line_count = regexp_count(content, '\r\n?|\n') + "
            "CASE WHEN right(content, 1) IN (chr(10), chr(13)) THEN 0 ELSE 1 END",
            name="ck_knowledge_document_content",
        ),
        sa.CheckConstraint(
            "sha256 = encode(sha256(convert_to(content, 'UTF8')), 'hex')",
            name="ck_knowledge_document_digest",
        ),
        sa.ForeignKeyConstraint(
            ["index_id"],
            ["knowledge_indexes.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("index_id", "id", "line_count", name="uq_knowledge_document_scope"),
        sa.UniqueConstraint("index_id", "source_key", name="uq_knowledge_document_source"),
    )
    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("index_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading_path", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.Column("source_lines", postgresql.INT4MULTIRANGE(), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("embedding", VECTOR(), nullable=False),
        sa.CheckConstraint(
            "NOT isempty(source_lines) AND source_lines <@ int4multirange(int4range(1, line_count, '[]'))",
            name="ck_knowledge_chunk_lines",
        ),
        sa.CheckConstraint("ordinal >= 0 AND btrim(content) <> ''", name="ck_knowledge_chunk_content"),
        sa.CheckConstraint(
            "vector_dims(embedding) = dimensions AND vector_norm(embedding) > 0",
            name="ck_knowledge_chunk_embedding",
        ),
        sa.ForeignKeyConstraint(
            ["index_id", "dimensions"],
            ["knowledge_indexes.id", "knowledge_indexes.dimensions"],
            name="fk_knowledge_chunk_index",
        ),
        sa.ForeignKeyConstraint(
            ["index_id", "document_id", "line_count"],
            [
                "knowledge_documents.index_id",
                "knowledge_documents.id",
                "knowledge_documents.line_count",
            ],
            name="fk_knowledge_chunk_document",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "ordinal", name="uq_knowledge_chunk_ordinal"),
    )
    op.create_index(
        op.f("ix_knowledge_chunks_index_id"), "knowledge_chunks", ["index_id"], unique=False
    )
    # 应用只维护知识库元数据。版本、原文和片段允许新增与读取，禁止覆写历史行。
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                GRANT SELECT, INSERT (name, description), UPDATE (name, description, deleted_at)
                    ON public.knowledge_bases TO studio_app;
                GRANT SELECT, INSERT (base_id, revision, strategy, chunk_size, chunk_overlap,
                    embedding_model, dimensions) ON public.knowledge_indexes TO studio_app;
                GRANT SELECT, INSERT (index_id, source_key, title, source_url, source_version,
                    source_updated_at, content, sha256, line_count)
                    ON public.knowledge_documents TO studio_app;
                GRANT SELECT, INSERT (index_id, document_id, ordinal, heading_path, content,
                    line_count, source_lines, dimensions, embedding)
                    ON public.knowledge_chunks TO studio_app;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    # 保留其他模块也可能使用的 vector 扩展，不静默删除已有知识库数据。
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM knowledge_bases) THEN
                RAISE EXCEPTION 'Export and clear knowledge bases before downgrading';
            END IF;
        END $$;
    """)
    op.drop_index(op.f("ix_knowledge_chunks_index_id"), table_name="knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_documents")
    op.drop_table("knowledge_indexes")
    op.drop_table("knowledge_bases")
