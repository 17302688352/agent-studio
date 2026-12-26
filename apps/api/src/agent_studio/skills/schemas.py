from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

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
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    version: str
    description: str
    created_at: datetime


class SkillVersionDetail(SkillVersionSummary):
    instructions: str
    resources: dict[str, str]


class SkillVersionPage(BaseModel):
    items: list[SkillVersionSummary]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)


class SkillError(BaseModel):
    detail: str
