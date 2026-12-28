"""create mcp servers tools and references

Revision ID: 436817e885ec
Revises: 7af8439c216b
Create Date: 2026-12-28 21:22:21.579325

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '436817e885ec'
down_revision: Union[str, Sequence[str], None] = '7af8439c216b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('mcp_servers',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('transport', sa.String(length=8), nullable=False),
        sa.Column('target', sa.Text(), nullable=False),
        sa.Column('credential_ref', sa.String(length=64), nullable=True),
        sa.Column('enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('revision', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('discovered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.String(length=64), nullable=True),
        sa.CheckConstraint("(transport = 'stdio' AND target = 'dependencies' AND credential_ref IS NULL) OR transport = 'http'", name='ck_mcp_server_transport'),
        sa.CheckConstraint('revision > 0', name='ck_mcp_server_revision'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_mcp_servers_name', 'mcp_servers', [sa.literal_column('lower(name)')], unique=True)
    op.create_table('agent_mcp_tools',
        sa.Column('server_id', sa.Uuid(), nullable=False),
        sa.Column('agent_id', sa.Uuid(), nullable=False),
        sa.Column('tool_name', sa.String(length=256), nullable=False),
        sa.Column('definition_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['agent_id'], ['agents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['server_id'], ['mcp_servers.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('server_id', 'agent_id', 'tool_name')
    )
    op.create_table('mcp_tools',
        sa.Column('server_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=256), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('input_schema', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('definition_id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.ForeignKeyConstraint(['server_id'], ['mcp_servers.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('server_id', 'name')
    )
    # 部署先建应用角色。11.7 只读 Agent 引用，绑定写权限在 11.9 分配。
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                GRANT SELECT, DELETE ON public.mcp_servers, public.mcp_tools TO studio_app;
                GRANT INSERT (name, transport, target, credential_ref, enabled),
                      UPDATE (name, transport, target, credential_ref, enabled, revision, discovered_at, last_error)
                    ON public.mcp_servers TO studio_app;
                GRANT INSERT (server_id, name, description, input_schema, fingerprint),
                      UPDATE (description, input_schema, fingerprint, definition_id)
                    ON public.mcp_tools TO studio_app;
                GRANT SELECT ON public.agent_mcp_tools TO studio_app;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('mcp_tools')
    op.drop_table('agent_mcp_tools')
    op.drop_index('uq_mcp_servers_name', table_name='mcp_servers')
    op.drop_table('mcp_servers')
