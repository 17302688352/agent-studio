"""为 1024 维片段建立部分 HNSW 索引。"""

from alembic import op

revision = "5b7db342dea1"
down_revision = "3fd463315abb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 保留无维度约束的原列，其他维度继续精确查询。
    op.execute("""
        CREATE INDEX ix_knowledge_chunks_cosine_1024
        ON knowledge_chunks USING hnsw ((embedding::vector(1024)) vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
        WHERE dimensions = 1024
    """)


def downgrade() -> None:
    op.drop_index("ix_knowledge_chunks_cosine_1024", table_name="knowledge_chunks")
