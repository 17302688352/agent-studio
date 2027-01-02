from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from agent_studio.database import Base


class ConversationSession(Base):
    __tablename__ = "sessions"

    __table_args__ = (
        # 必须为正整数
        CheckConstraint(
            "agent_revision >= 1",
            name="ck_sessions_agent_revision_positive",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    agent_id: Mapped[UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"),
    )
    agent_revision: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Turn(Base):
    __tablename__ = "turns"

    __table_args__ = (
        # 1. 请求幂等联合唯一约束
        UniqueConstraint(
            "session_id",
            "request_id",
            name="uq_turns_session_request",
        ),
        # 2. 轮次编号联合唯一约束
        UniqueConstraint(
            "session_id",
            "turn_no",
            name="uq_turns_session_turn_no",
        ),
        # 3. 轮次编号正整数约束
        CheckConstraint(
            "turn_no >= 1",
            name="ck_turns_turn_no_positive",
        ),
        # 4. 状态合法性约束
        CheckConstraint(
            """
            status IN (
                'pending',
                'running',
                'completed',
                'failed',
                'cancelled',
                'timed_out',
                'interrupted'
            )
            """,
            name="ck_turns_status",
        ),
        # 5. 状态与结束时间一致性约束
        CheckConstraint(
            """
            (
                status IN ('pending', 'running')
                AND finished_at IS NULL
            )
            OR
            (
                status NOT IN ('pending', 'running')
                AND finished_at IS NOT NULL
            )
            """,
            name="ck_turns_finished_at",
        ),
        # 6. 同一会话只允许一个活跃轮次
        Index(
            "uq_turns_one_active_per_session",
            "session_id",
            unique=True,
            postgresql_where=text(
                "status IN ('pending', 'running')"
            ),
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"),
    )
    turn_no: Mapped[int] = mapped_column(Integer)
    request_id: Mapped[UUID] = mapped_column()
    question: Mapped[str] = mapped_column(Text)
    # 与 Turn 一同插入。应用账号只能读取，不能事后更换索引或授权代次。
    knowledge_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    answer: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(24),
        server_default=text("'pending'"),
    )
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )


class TurnEvent(Base):
    __tablename__ = "turn_events"

    __table_args__ = (
        # 1. sequence 必须大于等于 1
        CheckConstraint(
            "sequence >= 1",
            name="ck_turn_events_sequence_positive",
        ),
        # 2. 每个 Turn 最多只能拥有一个 terminal 事件
        Index(
            "uq_turn_events_one_terminal",
            "turn_id",
            unique=True,
            postgresql_where=text("event_type = 'terminal'"),
        ),
    )

    turn_id: Mapped[UUID] = mapped_column(
        ForeignKey("turns.id", ondelete="CASCADE"),
        primary_key=True,
    )
    sequence: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
