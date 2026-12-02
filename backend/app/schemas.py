from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

T = TypeVar("T")
Status = Literal["PUBLISHED", "DRAFT", "DISABLED"]
RelationType = Literal["IS_A", "PART_OF", "USES", "REQUIRES", "CONTRASTS_WITH"]


class Schema(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        str_strip_whitespace=True,
    )


class Page(Schema, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class SourceInput(Schema):
    title: str = Field(min_length=1, max_length=200)
    publisher: str = Field(default="", max_length=100)
    type: Literal["官方文档", "教材章节", "技术文章", "上传文档"] = "官方文档"
    url: str = Field(default="", max_length=2000)
    locator: str = Field(default="", max_length=500)

    @field_validator("url")
    @classmethod
    def valid_url(cls, value: str) -> str:
        if value:
            from urllib.parse import urlsplit

            parts = urlsplit(value)
            if (
                parts.scheme not in {"http", "https"}
                or not parts.hostname
                or parts.username
                or parts.password
            ):
                raise ValueError("HTTP(S) URL required")
        return value


class SourceView(SourceInput):
    id: str
    status: str


class KnowledgeInput(Schema):
    name: str = Field(min_length=1, max_length=100)
    semantic_key: str = Field(min_length=1, max_length=255, pattern=r"^\S+$")
    aliases: str = Field(default="", max_length=500)
    scope: str = Field(default="Java", max_length=100)
    topic: str = Field(default="", max_length=100)
    summary: str = Field(min_length=1, max_length=2000)
    content: str = Field(default="", max_length=50000)
    applicability: str = Field(default="", max_length=500)
    source_id: str = Field(default="", max_length=36)
    status: Status = "DRAFT"


class KnowledgeView(KnowledgeInput):
    id: str
    updated_at: str


class RelationInput(Schema):
    from_id: str = Field(alias="from", min_length=1, max_length=36)
    to: str = Field(min_length=1, max_length=36)
    type: RelationType
    explanation: str = Field(min_length=1, max_length=2000)
    source_id: str = Field(min_length=1, max_length=36)
    applicability: str = Field(default="", max_length=500)
    status: Status = "PUBLISHED"


class RelationView(RelationInput):
    id: str


class DocumentView(Schema):
    id: str
    name: str
    type: str = "上传文档"
    size: str
    byte_size: int
    scope: str
    description: str
    status: str
    stage: str
    progress: int
    segments: int
    created_at: str
    error: str | None
    knowledge_ids: list[str]
    relation_ids: list[str]
    extraction_status: str = "NOT_RUN"
    extraction_error: str | None = None
    extraction_progress: int = 0
    processed_segments: int = 0


class TaskView(Schema):
    id: str
    document_id: str
    status: str
    attempts: int
    error: str | None
    kind: str = "TEXT"
