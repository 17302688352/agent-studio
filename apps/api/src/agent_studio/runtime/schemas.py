from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from agent_studio.agents.schemas import ExpectedRevision
from agent_studio.chat import ReplyDone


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
    answer: str | None
    status: str
    error_code: str | None
    created_at: datetime
    finished_at: datetime | None


class TurnHistoryItem(TurnRead):
    result: ReplyDone | None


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
