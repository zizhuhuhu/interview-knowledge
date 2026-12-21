from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request

from app.auth import Admin, require_admin
from app.dependencies import Db
from app.errors import AppError
from app.graph import GraphRepository, public_data
from app.highlights import knowledge_highlights
from app.knowledge_structure import knowledge_paths
from app.models import Document
from app.relation_origins import relation_origins
from app.schemas import (
    KnowledgeInput,
    KnowledgeView,
    Page,
    RelationInput,
    RelationView,
    SourceInput,
    SourceView,
)

router = APIRouter(
    prefix="/api/v1/admin", tags=["知识库管理"], dependencies=[Depends(require_admin)]
)
PageNumber = Annotated[int, Query(ge=1, le=1000000)]
PageSize = Annotated[int, Query(alias="pageSize", ge=1, le=100)]
Search = Annotated[str, Query(max_length=200)]


def graph(request: Request) -> GraphRepository:
    return request.app.state.graph


Graph = Annotated[GraphRepository, Depends(graph)]


@router.get("/sources")
def list_sources(
    repo: Graph, page: PageNumber = 1, page_size: PageSize = 100, q: Search = ""
) -> Page[SourceView]:
    rows, total = repo.list_nodes("Source", page, page_size, q=q)
    return Page(
        items=[public_data(row, SourceView) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/sources", status_code=201)
def create_source(payload: SourceInput, repo: Graph, actor: Admin) -> SourceView:
    return public_data(
        repo.save_source(str(uuid4()), payload, actor.user.id, True), SourceView
    )


@router.get("/sources/{resource_id}")
def source_detail(resource_id: str, repo: Graph) -> SourceView:
    return public_data(repo.get("Source", resource_id), SourceView)


@router.put("/sources/{resource_id}")
def update_source(
    resource_id: str, payload: SourceInput, repo: Graph, actor: Admin
) -> SourceView:
    return public_data(
        repo.save_source(resource_id, payload, actor.user.id, False), SourceView
    )


@router.delete("/sources/{resource_id}", status_code=204)
def delete_source(resource_id: str, repo: Graph, actor: Admin) -> None:
    repo.delete("Source", resource_id, actor.user.id)


@router.get("/knowledge")
def list_knowledge(
    repo: Graph,
    db: Db,
    page: PageNumber = 1,
    page_size: PageSize = 100,
    q: Search = "",
    status: str = "",
    scope: str = "",
    document_id: Annotated[str, Query(alias="documentId")] = "",
    missing: bool = False,
) -> Page[KnowledgeView]:
    ids = None
    if document_id:
        document = db.get(Document, document_id)
        if document is None or document.deleted_at:
            raise AppError(404, "NOT_FOUND", "文档不存在")
        ids = document.knowledge_ids
    rows, total = repo.list_nodes(
        "Knowledge",
        page,
        page_size,
        q=q,
        status=status,
        scope=scope,
        ids=ids,
        missing=missing,
    )
    highlights = knowledge_highlights(db, rows, document_id)
    paths = knowledge_paths(db, rows, document_id)
    return Page(
        items=[
            public_data(
                {
                    **row,
                    "sourceHighlights": highlights.get(row["id"], []),
                    "documentPaths": paths.get(row["id"], []),
                },
                KnowledgeView,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/knowledge", status_code=201)
def create_knowledge(
    payload: KnowledgeInput, repo: Graph, actor: Admin
) -> KnowledgeView:
    return public_data(
        repo.save_knowledge(str(uuid4()), payload, actor.user.id, True), KnowledgeView
    )


@router.get("/knowledge/{resource_id}")
def knowledge_detail(resource_id: str, repo: Graph, db: Db) -> KnowledgeView:
    row = repo.get("Knowledge", resource_id)
    highlights = knowledge_highlights(db, [row])
    paths = knowledge_paths(db, [row])
    return public_data(
        {
            **row,
            "sourceHighlights": highlights.get(resource_id, []),
            "documentPaths": paths.get(resource_id, []),
        },
        KnowledgeView,
    )


@router.put("/knowledge/{resource_id}")
def update_knowledge(
    resource_id: str, payload: KnowledgeInput, repo: Graph, actor: Admin, db: Db
) -> KnowledgeView:
    row = repo.save_knowledge(resource_id, payload, actor.user.id, False)
    highlights = knowledge_highlights(db, [row])
    paths = knowledge_paths(db, [row])
    return public_data(
        {
            **row,
            "sourceHighlights": highlights.get(resource_id, []),
            "documentPaths": paths.get(resource_id, []),
        },
        KnowledgeView,
    )


@router.delete("/knowledge/{resource_id}", status_code=204)
def delete_knowledge(resource_id: str, repo: Graph, actor: Admin) -> None:
    repo.delete("Knowledge", resource_id, actor.user.id)


@router.get("/relations")
def list_relations(
    repo: Graph,
    db: Db,
    page: PageNumber = 1,
    page_size: PageSize = 100,
    q: Search = "",
    type: str = "",
) -> Page[RelationView]:
    rows, total = repo.list_relations(page, page_size, q=q, kind=type)
    origins = relation_origins(db, rows)
    return Page(
        items=[
            public_data(
                {**row, "sourceOrigins": origins.get(row["id"], [])}, RelationView
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/relations", status_code=201)
def create_relation(payload: RelationInput, repo: Graph, actor: Admin) -> RelationView:
    return public_data(
        repo.save_relation(str(uuid4()), payload, actor.user.id, True), RelationView
    )


@router.put("/relations/{resource_id}")
def update_relation(
    resource_id: str, payload: RelationInput, repo: Graph, actor: Admin, db: Db
) -> RelationView:
    row = repo.save_relation(resource_id, payload, actor.user.id, False)
    origins = relation_origins(db, [row])
    return public_data(
        {**row, "sourceOrigins": origins.get(resource_id, [])}, RelationView
    )


@router.get("/relations/{resource_id}")
def relation_detail(resource_id: str, repo: Graph, db: Db) -> RelationView:
    row = repo.get_relation(resource_id)
    origins = relation_origins(db, [row])
    return public_data(
        {**row, "sourceOrigins": origins.get(resource_id, [])}, RelationView
    )


@router.delete("/relations/{resource_id}", status_code=204)
def delete_relation(resource_id: str, repo: Graph, actor: Admin) -> None:
    repo.delete("Relation", resource_id, actor.user.id)
