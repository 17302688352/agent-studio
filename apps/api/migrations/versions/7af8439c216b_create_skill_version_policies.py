"""Create skill version policies and backfill existing snapshots."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "7af8439c216b"
down_revision = "f1edd013a1d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "skill_version_policies",
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("skill_versions.id"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("required_tools", postgresql.JSONB(), nullable=False),
        sa.Column("optional_tools", postgresql.JSONB(), nullable=False),
    )
    # 两个已审查版本可在缺少查询工具时降级运行，其他历史版本不推断依赖。
    op.execute("""
        INSERT INTO skill_version_policies (version_id, required_tools, optional_tools)
        SELECT id, '[]'::jsonb,
               CASE WHEN name IN ('dependency-upgrade-review', 'release-summary')
                          AND version = '1.0.0'
                    THEN '["get_npm_latest", "get_github_release"]'::jsonb
                    ELSE '[]'::jsonb END
        FROM skill_versions
    """)


def downgrade() -> None:
    op.drop_table("skill_version_policies")
