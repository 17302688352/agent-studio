"""知识库的公开契约。返回引用坐标和分数，不暴露向量。"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from agent_studio.knowledge.embedding import EmbeddingUsage

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]+$")]


class BaseWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Text = Field(max_length=120)
    description: str = Field(default="", max_length=2000, pattern=r"^[^\x00]*$")


class BaseSummary(BaseModel):
    id: UUID
    name: str
    description: str
    revision: int
    documents: int
    chunks: int
    indexed_at: datetime | None


class KnowledgeReference(BaseModel):
    base_id: UUID
    name: str
    index_id: UUID
    revision: int


class DocumentSummary(BaseModel):
    id: UUID
    source_key: str
    title: str
    source_version: str | None
    source_url: str | None
    source_updated_at: datetime | None
    line_count: int
    chunks: int


class BaseDetail(BaseSummary):
    files: list[DocumentSummary]
    strategy: str | None
    chunk_size: int | None
    chunk_overlap: int | None
    embedding_model: str | None
    dimensions: int | None


class Passage(BaseModel):
    id: UUID
    ordinal: int
    heading_path: list[str]
    content: str
    # API 采用编辑器可见行号，两端均包含。
    lines: list[tuple[int, int]]


class DocumentDetail(BaseModel):
    revision: int
    content: str
    passages: list[Passage]


class DocumentWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)
    source_key: Text = Field(max_length=256)
    title: Text = Field(max_length=512)
    content: str = Field(min_length=1, max_length=100_000)
    source_version: Text | None = Field(default=None, max_length=100)
    source_url: Text | None = Field(default=None, max_length=2048, pattern=r"^https?://\S+$")
    source_updated_at: datetime | None = None


class SearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Text = Field(max_length=512)
    mode: Literal["keyword", "vector"]
    prefer_hnsw: bool = Field(default=False, description="允许规划器使用 1024 维 HNSW，默认精确检索")
    expected_revision: int = Field(ge=0)
    top_k: int = Field(default=5, ge=1, le=20)
    source_version: Text | None = Field(default=None, max_length=100)


class SearchHit(Passage):
    document_id: UUID
    source_key: str
    title: str
    source_version: str | None
    source_url: str | None
    score: float


class SearchResult(BaseModel):
    revision: int
    mode: Literal["keyword", "vector"]
    elapsed_ms: int
    usage: EmbeddingUsage
    hits: list[SearchHit]
