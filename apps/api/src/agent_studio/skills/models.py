from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from agent_studio.database import Base


# 正文与资源保存在同一条版本记录中，Agent 可通过 UUID 固定引用。
class SkillVersion(Base):
    __tablename__ = "skill_versions"

    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_skill_versions_name_version"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    name: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(String(1024))
    instructions: Mapped[str] = mapped_column(Text)
    resources: Mapped[dict[str, str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


# 版本主键同时作为外键，启停只修改策略，保留原始内容快照。
class SkillVersionPolicy(Base):
    __tablename__ = "skill_version_policies"

    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("skill_versions.id"),
        primary_key=True,
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true"),
    )
    required_tools: Mapped[list[str]] = mapped_column(JSONB)
    optional_tools: Mapped[list[str]] = mapped_column(JSONB)


# 每个技能名只有一份工作副本。重新创建会得到新 UUID，旧标签页不能修改新草稿。
class SkillDraft(Base):
    __tablename__ = "skill_drafts"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    name: Mapped[str] = mapped_column(String(64), unique=True)
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    content: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
