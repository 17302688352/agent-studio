from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SKILL_NAME_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SKILL_VERSION_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"


class SkillMetadata(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        str_strip_whitespace=True,
    )

    version: str = Field(
        max_length=32,
        pattern=SKILL_VERSION_PATTERN,
    )


class SkillHeader(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        str_strip_whitespace=True,
    )

    name: str = Field(min_length=1, max_length=64, pattern=SKILL_NAME_PATTERN)
    description: str = Field(min_length=1, max_length=1024)
    metadata: SkillMetadata


# 复用头部约束。正文必须有非空白字符，同时保留 Markdown 的缩进和行尾空格。
class ParsedSkill(SkillHeader):
    instructions: Annotated[str, StringConstraints(strip_whitespace=False, pattern=r"\S")]


# 资源键和正文按读取结果保存，避免头部的空白清理规则改变 Markdown 内容。
ResourceText = Annotated[str, StringConstraints(strip_whitespace=False)]


class SkillPackage(ParsedSkill):
    resources: dict[ResourceText, ResourceText] = Field(default_factory=dict)


class SkillVersionSummary(BaseModel):
    origin: str
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    version: str
    description: str
    created_at: datetime
    enabled: bool


class SkillVersionDetail(SkillVersionSummary):
    required_tools: list[str]
    optional_tools: list[str]
    instructions: str
    resources: dict[str, str]


class SkillVersionPage(BaseModel):
    items: list[SkillVersionSummary]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)


class SkillError(BaseModel):
    detail: str


class SkillVersionImport(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    name: str = Field(
        min_length=1,
        max_length=64,
        pattern=SKILL_NAME_PATTERN,
    )

    required_tools: list[str] = Field(default_factory=list)
    optional_tools: list[str] = Field(default_factory=list)

    # 清理空白后检查两组依赖，拒绝组内重复或同时标为必需和可选的工具。
    @model_validator(mode="after")
    def validate_tools(self) -> "SkillVersionImport":
        tools = self.required_tools + self.optional_tools
        if any(not tool for tool in tools):
            raise ValueError("工具名称不能为空")
        if len(tools) != len(set(tools)):
            raise ValueError("工具名称不能重复，也不能同时属于必需和可选依赖")
        return self


class SkillVersionSetEnabled(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(strict=True)


class SkillVersionPolicyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version_id: UUID
    enabled: bool
    required_tools: list[str]
    optional_tools: list[str]


class SkillDependencyCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: UUID
    agent_id: UUID
    enabled: bool
    available: bool
    missing_required_tools: list[str]
    missing_optional_tools: list[str]


class ReadSkillArgs(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
    )

    name: str = Field(
        min_length=1,
        max_length=64,
        pattern=SKILL_NAME_PATTERN,
        description="当前可用技能目录中的技能名称",
    )


class ReadSkillResourceArgs(ReadSkillArgs):
    # 只接收导入时生成的 references 键，提前拒绝 PostgreSQL 文本不支持的空字符。
    path: str = Field(
        pattern=r"^references/[^\x00]+$",
        description="技能正文引用的资源相对路径，例如 references/checklist.md",
    )


# 未完成的描述、版本和引用可以保存，发布时再按 SkillPackage 严格校验。
DraftText = Annotated[str, StringConstraints(pattern=r"^[^\x00]*$")]


class SkillDraftContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: DraftText = Field(max_length=32)
    description: DraftText = Field(max_length=1024)
    instructions: DraftText = Field(max_length=200_000)
    resources: dict[DraftText, Annotated[DraftText, Field(max_length=100_000)]] = Field(max_length=50)
    required_tools: list[DraftText] = Field(max_length=100)
    optional_tools: list[DraftText] = Field(max_length=100)


class SkillDraftCreate(BaseModel):
    origin: Literal["editor", "upload"] = "editor"
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=64, pattern=SKILL_NAME_PATTERN)
    content: SkillDraftContent


class SkillDraftRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1, le=2147483647, strict=True)


class SkillDraftUpdate(SkillDraftRevision):
    content: SkillDraftContent


class SkillDraftSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    revision: int
    updated_at: datetime


class SkillDraftRead(SkillDraftSummary):
    content: SkillDraftContent


class SkillReference(BaseModel):
    agent_id: UUID
    name: str
    revision: int
    version_id: UUID


class SkillHistory(BaseModel):
    versions: list[SkillVersionSummary]
    references: list[SkillReference]
    draft: SkillDraftSummary | None


class SwitchAgent(SkillDraftRevision):
    agent_id: UUID
    version_id: UUID


class SwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agents: list[SwitchAgent] = Field(min_length=1, max_length=100)


class RestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: UUID | None = None
    revision: int | None = Field(None, ge=1, strict=True)


class RemoveSkill(RestoreRequest):
    version_ids: list[UUID] = Field(min_length=1)


class SkillToolOption(BaseModel):
    name: str
    source: str
