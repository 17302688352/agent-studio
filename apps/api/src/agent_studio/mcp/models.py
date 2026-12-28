from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from agent_studio.database import Base


class MCPServerRecord(Base):
    __tablename__ = "mcp_servers"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    name: Mapped[str] = mapped_column(String(100))
    transport: Mapped[str] = mapped_column(String(8))
    # stdio 只存受信入口名，HTTP 存端点。令牌从部署环境读取。
    target: Mapped[str] = mapped_column(Text)
    credential_ref: Mapped[str | None] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    discovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        Index("uq_mcp_servers_name", func.lower(name), unique=True),
        CheckConstraint("revision > 0", name="ck_mcp_server_revision"),
        CheckConstraint(
            "(transport = 'stdio' AND target = 'dependencies' AND credential_ref IS NULL)"
            " OR transport = 'http'", name="ck_mcp_server_transport",
        ),
    )


class MCPToolRecord(Base):
    __tablename__ = "mcp_tools"

    server_id: Mapped[UUID] = mapped_column(
        ForeignKey("mcp_servers.id", ondelete="CASCADE"), primary_key=True,
    )
    name: Mapped[str] = mapped_column(String(256), primary_key=True)
    description: Mapped[str] = mapped_column(Text)
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fingerprint: Mapped[str] = mapped_column(String(64))
    # 摘要判断内容变化，独立版本 ID 防止删除后同名重建自动恢复授权。
    definition_id: Mapped[UUID] = mapped_column(server_default=text("gen_random_uuid()"))


class AgentMCPTool(Base):
    __tablename__ = "agent_mcp_tools"
    __table_args__ = (Index("ix_agent_mcp_tools_agent", "agent_id"),)

    # 只引用服务，目录工具消失时保留原授权记录供复核。
    server_id: Mapped[UUID] = mapped_column(
        ForeignKey("mcp_servers.id", ondelete="RESTRICT"), primary_key=True,
    )
    agent_id: Mapped[UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True,
    )
    tool_name: Mapped[str] = mapped_column(String(256), primary_key=True)
    definition_id: Mapped[UUID]
    skill_alias: Mapped[str | None] = mapped_column(String(64))
