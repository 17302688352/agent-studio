"""create turn events

Revision ID: 5e4189ffc3a1
Revises: 3913c9c288ed
Create Date: 2026-12-23 22:31:27.433700

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '5e4189ffc3a1'
down_revision: Union[str, Sequence[str], None] = '3913c9c288ed'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "turn_events",
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sequence >= 1", name="ck_turn_events_sequence_positive"),
        sa.ForeignKeyConstraint(["turn_id"], ["turns.id"]),
        sa.PrimaryKeyConstraint("turn_id", "sequence"),
    )
    op.create_index(
        "uq_turn_events_one_terminal",
        "turn_events",
        ["turn_id"],
        unique=True,
        postgresql_where=sa.text("event_type = 'terminal'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_turn_events_one_terminal", table_name="turn_events")
    op.drop_table("turn_events")
