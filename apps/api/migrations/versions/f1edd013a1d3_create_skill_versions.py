"""create skill versions

Revision ID: f1edd013a1d3
Revises: 5e4189ffc3a1
Create Date: 2026-12-26 17:16:20.658546

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'f1edd013a1d3'
down_revision: Union[str, Sequence[str], None] = '5e4189ffc3a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "skill_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("description", sa.String(length=1024), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("resources", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "version", name="uq_skill_versions_name_version"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("skill_versions")
