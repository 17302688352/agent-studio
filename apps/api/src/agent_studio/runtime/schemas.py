from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from agent_studio.agents.schemas import ExpectedRevision
from agent_studio.chat import ReplyDone, TokenUsage
from agent_studio.knowledge.schemas import KnowledgeReference


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: ExpectedRevision


class SessionRead(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
    )

    id: UUID
    agent_id: UUID
    agent_revision: int
    created_at: datetime


class SessionSummary(SessionRead):
    title: str | None
    active: bool


class SessionPage(BaseModel):
    items: list[SessionSummary]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class TurnRead(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
    )

    id: UUID
    session_id: UUID
    turn_no: int
    request_id: UUID
    question: str
    knowledge_snapshot: list[KnowledgeReference] = Field(default_factory=list)
    answer: str | None
    status: str
    error_code: str | None
    created_at: datetime
    finished_at: datetime | None


class RunStep(BaseModel):
    """仅供调试展示的步骤快照，不记录提示词、原始参数和完整工具响应。"""

    key: str
    kind: Literal["model", "tool"]
    iteration: int
    name: str
    state: Literal["running", "tools", "answer", "limit", "success", "error"]
    mcp_server_id: UUID | None = None
    mcp_server_name: str | None = None
    mcp_definition_id: UUID | None = None
    mcp_transport: Literal["stdio", "http"] | None = None
    mcp_tool: str | None = None
    model_call_ref: str | None = None
    mcp_request_id: int | None = None
    duration_ms: int | None = None
    usage: TokenUsage | None = None
    package: str | None = None
    version: str | None = None
    summary: str | None = None
    source: str | None = None
    error_code: str | None = None


class TurnHistoryItem(TurnRead):
    result: ReplyDone | None
    steps: list[RunStep] = Field(default_factory=list)


class TurnPage(BaseModel):
    items: list[TurnHistoryItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class RuntimeErrorResponse(BaseModel):
    detail: str


class TurnCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    request_id: UUID
    question: str = Field(
        min_length=1,
        max_length=2000,
    )
