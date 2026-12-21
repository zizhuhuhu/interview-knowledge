"""Member-scoped read/generate API for the published knowledge learning experience.

The administrator and member routers have different URL spaces and auth
dependencies, while delegating to the same learning and source-reading services.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select

from app.dependencies import Db
from app.errors import AppError
from app.graph import GraphRepository
from app.learning_api import (
    JobRequest,
    create_job as create_learning_job,
    document_outline as read_document_outline,
    read_dimension as read_learning_dimension,
    read_item as read_learning_item,
    read_job as read_learning_job,
    read_learning as read_learning_summary,
)
from app.members import current_member
from app.models import Document, LearningJob, LearningProfile, Member
from app.reading import knowledge_reading

router = APIRouter(prefix="/api/v1/user", tags=["用户学习"])
CurrentMember = Annotated[Member, Depends(current_member)]


def graph(request: Request) -> GraphRepository:
    return request.app.state.graph


Graph = Annotated[GraphRepository, Depends(graph)]


def member_document(db, document_id: str) -> Document:
    row = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.deleted_at.is_(None),
            Document.uploaded_by.is_not(None),
        )
    )
    if row is None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "知识文档不存在")
    return row


def assert_knowledge_access(
    db, repo: GraphRepository, knowledge_id: str, document_id: str = ""
) -> None:
    try:
        node = repo.get("Knowledge", knowledge_id)
    except AppError as exc:
        if exc.status == 404:
            raise AppError(404, "KNOWLEDGE_NOT_FOUND", "知识不存在") from exc
        raise
    if node.get("status") != "PUBLISHED":
        raise AppError(404, "KNOWLEDGE_NOT_FOUND", "知识不存在")
    if document_id and document_id != "all":
        document = member_document(db, document_id)
        if knowledge_id not in (document.knowledge_ids or []):
            raise AppError(404, "CONTEXT_MISMATCH", "该文档不包含此知识")
        return
    documents = db.scalars(
        select(Document).where(
            Document.deleted_at.is_(None), Document.uploaded_by.is_not(None)
        )
    ).all()
    if not any(knowledge_id in (item.knowledge_ids or []) for item in documents):
        raise AppError(404, "KNOWLEDGE_NOT_FOUND", "知识不存在")


def assert_profile_access(
    db, repo: GraphRepository, profile_id: str
) -> LearningProfile:
    profile = db.get(LearningProfile, profile_id)
    if profile is None:
        raise AppError(404, "PROFILE_NOT_FOUND", "学习档案不存在")
    assert_knowledge_access(db, repo, profile.knowledge_id, profile.document_id or "")
    return profile


@router.get("/knowledge/{knowledge_id}/learning")
def member_read_learning(
    knowledge_id: str,
    request: Request,
    db: Db,
    repo: Graph,
    user: CurrentMember,
    document_id: str = Query("", alias="documentId", max_length=36),
    technology_version: str = Query("", alias="technologyVersion", max_length=50),
):
    assert_knowledge_access(db, repo, knowledge_id, document_id)
    return read_learning_summary(
        knowledge_id, request, db, document_id, technology_version
    )


@router.post("/knowledge/{knowledge_id}/learning-jobs", status_code=202)
def member_create_learning_job(
    knowledge_id: str,
    body: JobRequest,
    request: Request,
    db: Db,
    repo: Graph,
    user: CurrentMember,
):
    assert_knowledge_access(db, repo, knowledge_id, body.document_id)
    return create_learning_job(knowledge_id, body, request, db)


@router.get("/learning-jobs/{job_id}")
def member_read_learning_job(job_id: str, db: Db, repo: Graph, user: CurrentMember):
    job = db.get(LearningJob, job_id)
    if job is None:
        raise AppError(404, "JOB_NOT_FOUND", "学习任务不存在")
    assert_profile_access(db, repo, job.profile_id)
    return read_learning_job(job_id, db)


@router.get(
    "/learning-profiles/{profile_id}/versions/{version_id}/dimensions/{dimension_id}"
)
def member_read_learning_dimension(
    profile_id: str,
    version_id: str,
    dimension_id: str,
    db: Db,
    repo: Graph,
    user: CurrentMember,
):
    assert_profile_access(db, repo, profile_id)
    return read_learning_dimension(profile_id, version_id, dimension_id, db)


@router.get("/learning-profiles/{profile_id}/versions/{version_id}/items/{item_id}")
def member_read_learning_item(
    profile_id: str,
    version_id: str,
    item_id: str,
    db: Db,
    repo: Graph,
    user: CurrentMember,
):
    assert_profile_access(db, repo, profile_id)
    return read_learning_item(profile_id, version_id, item_id, db)


@router.get("/documents/{document_id}/learning-outline")
def member_read_document_outline(
    document_id: str, db: Db, request: Request, user: CurrentMember
):
    member_document(db, document_id)
    return read_document_outline(document_id, db, request)


@router.get("/knowledge/{resource_id}/reading")
def member_read_knowledge_source(
    resource_id: str,
    repo: Graph,
    db: Db,
    request: Request,
    user: CurrentMember,
    document_id: str = Query("", alias="documentId", max_length=36),
    page: int = Query(1, ge=1, le=1000000),
    page_size: int = Query(5, alias="pageSize", ge=1, le=10),
):
    assert_knowledge_access(db, repo, resource_id, document_id)
    return knowledge_reading(
        resource_id, repo, db, request, document_id, page, page_size
    )
