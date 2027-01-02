"""Agent 授权与 Turn 只写一次的知识索引快照。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "2c0cb46944fc"
down_revision = "5b7db342dea1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_knowledge_grants",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "agent_id", sa.Uuid(), sa.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("base_id", sa.Uuid(), sa.ForeignKey("knowledge_bases.id"), nullable=False),
        sa.UniqueConstraint("agent_id", "base_id", name="uq_agent_knowledge_base"),
    )
    op.add_column(
        "turns",
        sa.Column("knowledge_snapshot", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                GRANT SELECT, DELETE, INSERT(agent_id, base_id) ON public.agent_knowledge_grants TO studio_app;
                GRANT SELECT(knowledge_snapshot), INSERT(knowledge_snapshot) ON public.turns TO studio_app;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM agent_knowledge_grants)
                OR EXISTS (SELECT 1 FROM turns WHERE knowledge_snapshot <> '[]'::jsonb) THEN
                RAISE EXCEPTION '已有知识库授权或快照，拒绝直接降级';
            END IF;
        END $$;
    """)
    op.drop_column("turns", "knowledge_snapshot")
    op.drop_table("agent_knowledge_grants")
