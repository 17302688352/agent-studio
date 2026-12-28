from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent_studio.mcp.schemas import MCPBinding
from agent_studio.runtime.harness import ExecutionLimits

# 与 agents.revision 的 PostgreSQL INTEGER 范围对齐，拒绝布尔值和字符串隐式转换。
ExpectedRevision = Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]


class AgentCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class AgentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    revision: int
    created_at: datetime
    archived_at: datetime | None


class AgentPage(BaseModel):
    items: list[AgentRead]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class AgentUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )

    description: str | None = None

    revision: ExpectedRevision

    @model_validator(mode="after")
    def validate_update(self) -> Self:
        # 1. 获取调用方实际传入的字段
        fields = self.model_fields_set

        # 2. 判断是否至少传入了 name 或 description
        if not ({"name", "description"} & fields):
            raise ValueError("至少需要提供 name 或 description 中的一个字段")

        # 3. 如果明确传入 name=null，拒绝请求
        if "name" in fields and self.name is None:
            raise ValueError("name 不能为 null")

        # 4. 返回 self
        return self


class AgentArchive(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: ExpectedRevision


class AgentSkillBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: UUID
    preload: bool = Field(default=False, strict=True)


class AgentDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    model_key: str = Field(min_length=1)
    system_prompt: str = Field(min_length=1)
    max_tokens: int = Field(strict=True, ge=1, le=4096)
    # 旧草稿缺少执行参数时使用默认值，读取不会改写数据库。
    limits: ExecutionLimits = Field(default_factory=ExecutionLimits)
    skills: list[AgentSkillBinding] = Field(default_factory=list)
    mcp_tools: list[MCPBinding] = Field(default_factory=list)

    # 先把各项解析为 UUID，再在整份草稿上检查重复绑定。
    @model_validator(mode="after")
    def validate_skill_bindings(self) -> Self:
        version_ids = [binding.version_id for binding in self.skills]
        if len(version_ids) != len(set(version_ids)):
            raise ValueError("技能绑定中存在重复的 version_id")
        return self


class AgentDraftSave(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: ExpectedRevision
    draft: AgentDraft


class AgentDraftRead(BaseModel):
    agent_id: UUID
    revision: int
    draft: AgentDraft | None


class AgentError(BaseModel):
    detail: str


class AgentDebugRequest(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    revision: ExpectedRevision
    question: str = Field(min_length=1, max_length=2000)
