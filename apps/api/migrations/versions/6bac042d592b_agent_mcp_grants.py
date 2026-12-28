"""Give Studio ownership of per-agent tool grants."""
from alembic import op
import sqlalchemy as sa

revision = "6bac042d592b"
down_revision = "436817e885ec"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_mcp_tools", sa.Column("skill_alias", sa.String(64), nullable=True))
    op.create_index("ix_agent_mcp_tools_agent", "agent_mcp_tools", ["agent_id"])
    # 绑定按草稿整体替换，无需授予 UPDATE。
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                GRANT INSERT (agent_id, server_id, tool_name, definition_id, skill_alias),
                      DELETE ON public.agent_mcp_tools TO studio_app;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studio_app') THEN
                REVOKE INSERT (agent_id, server_id, tool_name, definition_id, skill_alias),
                       DELETE ON public.agent_mcp_tools FROM studio_app;
            END IF;
        END $$;
    """)
    op.drop_index("ix_agent_mcp_tools_agent", table_name="agent_mcp_tools")
    op.drop_column("agent_mcp_tools", "skill_alias")
