"""Authenticated, on-demand source reading for existing and future nodes."""

from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_, select

from app.auth import require_admin
from app.catalog import Graph, PageNumber
from app.dependencies import Db
from app.errors import AppError
from app.extractors import decode_bytes
from app.models import Document, KnowledgeCandidate
from app.schemas import Page, Schema
from app.source_reading import source_sections

router = APIRouter(
    prefix="/api/v1/admin/knowledge",
    tags=["知识阅读"],
    dependencies=[Depends(require_admin)],
)


class ReadingSection(Schema):
    id: str
    document_id: str
    document_name: str
    heading: str
    locator: str
    body: str
    afterword: str = ""
    format: Literal["markdown", "text"]
    match: Literal["section", "context"]


@router.get("/{resource_id}/reading")
def knowledge_reading(
    resource_id: str,
    repo: Graph,
    db: Db,
    request: Request,
    document_id: Annotated[str, Query(alias="documentId", max_length=36)] = "",
    page: PageNumber = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=10)] = 5,
) -> Page[ReadingSection]:
    node = repo.get("Knowledge", resource_id)
    query = (
        select(KnowledgeCandidate, Document)
        .join(Document, Document.id == KnowledgeCandidate.document_id)
        .where(
            KnowledgeCandidate.kind == "CONCEPT",
            KnowledgeCandidate.status == "APPROVED",
            or_(
                KnowledgeCandidate.created_knowledge_id == resource_id,
                KnowledgeCandidate.matched_id == resource_id,
            ),
            Document.deleted_at.is_(None),
        )
    )
    if document_id:
        query = query.where(Document.id == document_id)
    rows = db.execute(query.order_by(Document.created_at, KnowledgeCandidate.id)).all()
    grouped = {}
    for candidate, document in rows:
        if resource_id not in (document.knowledge_ids or []):
            continue
        entry = grouped.setdefault(document.id, (document, []))
        entry[1].extend(candidate.evidence or [])
    result = []
    root = request.app.state.settings.upload_dir.resolve()
    for document, evidence in grouped.values():
        markdown = None
        path = (root / document.object_key).resolve()
        if path.parent != root:
            raise AppError(500, "FILE_PATH_ERROR", "文件路径异常")
        if (
            Path(document.original_name).suffix.lower() in {".md", ".markdown"}
            and path.is_file()
            and path.stat().st_size <= 2_000_000
        ):
            markdown = (
                decode_bytes(path.read_bytes())
                .replace("\r\n", "\n")
                .replace("\r", "\n")
            )
        for section in source_sections(
            node["name"], document.segments or [], evidence, markdown
        ):
            key = section.pop("key")
            result.append(
                ReadingSection(
                    id=f"{document.id}:{key}",
                    document_id=document.id,
                    document_name=document.name,
                    **section,
                )
            )
    return Page(
        items=result[(page - 1) * page_size : page * page_size],
        total=len(result),
        page=page,
        page_size=page_size,
    )
