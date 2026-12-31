"""knowledge snapshot and embedding keys

Revision ID: 3fd463315abb
Revises: 7e77a5bbe47b
Create Date: 2026-12-31 15:15:34.239001

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3fd463315abb"
down_revision: str | Sequence[str] | None = "7e77a5bbe47b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 历史行无法证明当时的请求指令，保留 NULL 并在复用时跳过。
    op.add_column("knowledge_chunks", sa.Column("embedding_key", sa.String(length=64), nullable=True))
    op.create_index(
        op.f("ix_knowledge_chunks_embedding_key"), "knowledge_chunks", ["embedding_key"], unique=False
    )
    op.add_column(
        "knowledge_indexes", sa.Column("snapshot_digest", sa.String(length=64), nullable=True)
    )
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                GRANT INSERT (embedding_key) ON public.knowledge_chunks TO studio_app;
                GRANT INSERT (snapshot_digest) ON public.knowledge_indexes TO studio_app;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.drop_column("knowledge_indexes", "snapshot_digest")
    op.drop_index(op.f("ix_knowledge_chunks_embedding_key"), table_name="knowledge_chunks")
    op.drop_column("knowledge_chunks", "embedding_key")
