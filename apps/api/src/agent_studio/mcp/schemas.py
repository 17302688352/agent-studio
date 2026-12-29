from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

type Revision = Annotated[int, Field(strict=True, ge=1)]


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class MCPBinding(RequestBody):
    server_id: UUID
    tool_name: str = Field(min_length=1, max_length=256)
    definition_id: UUID
    skill_alias: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")


class MCPOption(BaseModel):
    server_id: UUID
    server_name: str
    transport: Literal["http", "stdio"]
    enabled: bool
    stale: bool
    tool_name: str
    definition_id: UUID
    description: str
    model_name: str


class MCPOptions(BaseModel):
    tools: list[MCPOption]
    local_tools: list[str]


class ServerCreate(RequestBody):
    name: str = Field(min_length=1, max_length=100)
    transport: Literal["stdio", "http"]
    target: str = Field(min_length=1, max_length=2048)
    credential_ref: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]{0,63}$")
    enabled: bool = Field(default=True, strict=True)

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        self.name = self.name.strip()
        if not self.name or "\x00" in self.name:
            raise ValueError("服务名称无效")
        if self.transport == "stdio" and (
            self.target != "dependencies" or self.credential_ref is not None
        ):
            raise ValueError("stdio 仅支持内置依赖服务")
        return self


class ServerUpdate(ServerCreate):
    revision: Revision
    enabled: bool = Field(strict=True)


class AtRevision(RequestBody):
    revision: Revision


class SetEnabled(AtRevision):
    enabled: bool = Field(strict=True)


class ToolTrial(AtRevision):
    tool_name: str = Field(min_length=1, max_length=256)
    definition_id: UUID
    arguments: dict[str, Any]
    confirm: bool = Field(strict=True)


class ServerRead(ServerCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    revision: int
    created_at: datetime
    discovered_at: datetime | None
    last_error: str | None


class ServerSummary(ServerRead):
    tool_count: int


class ServerPage(BaseModel):
    items: list[ServerSummary]
    page: int
    page_size: int
    total: int


class ToolDefinition(BaseModel):
    name: str = Field(min_length=1, max_length=256)
    description: str
    input_schema: dict[str, Any]
    fingerprint: str


class ToolRead(ToolDefinition):
    model_config = ConfigDict(from_attributes=True)
    definition_id: UUID


class ServerDetail(ServerRead):
    tools: list[ToolRead]


class ToolReference(BaseModel):
    agent_id: UUID
    agent_name: str
    tool_name: str
    definition_id: UUID
    state: Literal["current", "removed", "changed", "disabled", "stale"]


class ConnectionCheck(BaseModel):
    revision: int
    protocol_version: str
    duration_ms: int
    tool_count: int


class CatalogDiff(BaseModel):
    added: list[str]
    changed: list[str]
    removed: list[str]
    unchanged: list[str]


class Discovery(ConnectionCheck):
    diff: CatalogDiff
    tools: list[ToolDefinition]


class RefreshResult(BaseModel):
    server: ServerDetail
    diff: CatalogDiff


class TrialResult(BaseModel):
    request_id: UUID
    duration_ms: int
    rpc_id: int | None
    data: dict[str, Any]


class Problem(BaseModel):
    code: str
    message: str
    revision: int | None = None
    request_id: UUID | None = None


class ErrorResponse(BaseModel):
    detail: Problem
