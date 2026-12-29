"""skill history and agent lifecycle

Revision ID: 5857a002373b
Revises: a3d59f13977e
Create Date: 2026-12-29 16:44:48.766544

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5857a002373b'
down_revision: Union[str, Sequence[str], None] = 'a3d59f13977e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _session_keys(cascade: bool) -> None:
    # 只有删除 Agent 才级联清理对话。应用不需要单独获得各运行表的 DELETE 权限。
    for table, parent, key in (
        ("sessions", "agents", "agent_id"),
        ("turns", "sessions", "session_id"),
        ("turn_events", "turns", "turn_id"),
    ):
        name = f"{table}_{key}_fkey"
        op.drop_constraint(name, table, type_="foreignkey")
        op.create_foreign_key(name, table, parent, [key], ["id"], ondelete="CASCADE" if cascade else None)


def upgrade() -> None:
    _session_keys(True)
    op.create_table(
        "skill_switches",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("agent_id", sa.Uuid(), sa.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("previous_id", sa.Uuid(), sa.ForeignKey("skill_versions.id"), nullable=False),
        sa.Column("target_id", sa.Uuid(), sa.ForeignKey("skill_versions.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.add_column("skill_drafts", sa.Column("origin", sa.String(20), server_default="editor", nullable=False))
    op.add_column("skill_versions", sa.Column("origin", sa.String(20), server_default="legacy", nullable=False))
    op.add_column("skill_versions", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.drop_constraint("uq_skill_versions_name_version", "skill_versions", type_="unique")
    op.create_index("uq_skill_versions_active", "skill_versions", ["name", "version"],
                    unique=True, postgresql_where=sa.text("deleted_at IS NULL"))
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                GRANT DELETE ON public.agents TO studio_app;
                GRANT INSERT (origin), UPDATE (origin) ON public.skill_drafts TO studio_app;
                GRANT INSERT (origin), UPDATE (deleted_at) ON public.skill_versions TO studio_app;
                GRANT SELECT, INSERT (agent_id, revision, previous_id, target_id)
                    ON public.skill_switches TO studio_app;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    # 旧结构无法表达已删除的快照，拒绝将它们意外恢复为可用版本。
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM skill_versions WHERE deleted_at IS NOT NULL) THEN
                RAISE EXCEPTION 'Resolve retired skill snapshots before downgrading';
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                REVOKE DELETE ON public.agents FROM studio_app;
            END IF;
        END $$;
    """)
    _session_keys(False)
    op.drop_index("uq_skill_versions_active", table_name="skill_versions")
    op.create_unique_constraint("uq_skill_versions_name_version", "skill_versions", ["name", "version"])
    op.drop_column("skill_versions", "deleted_at")
    op.drop_column("skill_versions", "origin")
    op.drop_column("skill_drafts", "origin")
    op.drop_table("skill_switches")
