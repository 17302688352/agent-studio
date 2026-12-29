"""Editable skill drafts, independent of published snapshots."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a3d59f13977e"
down_revision = "6bac042d592b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "skill_drafts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("name", sa.String(64), unique=True, nullable=False),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    # 应用只修改内容和修订信息，发布后在同一事务内移除工作副本。
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                GRANT SELECT, INSERT (name, content), UPDATE (content, revision, updated_at),
                      DELETE ON public.skill_drafts TO studio_app;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.drop_table("skill_drafts")
