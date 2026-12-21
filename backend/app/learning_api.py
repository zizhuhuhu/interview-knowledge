"""Admin API for the six-dimension learning layer.

Reads never generate. Creating a job only enqueues durable work; the worker owns
generation and publication.
"""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import func, select

from app.auth import require_admin
from app.dependencies import Db
from app.errors import AppError
from app.learning_outline_store import current as current_outline
from app.learning_outline_store import latest as latest_outline
from app.learning_schemas import LearningSummary
from app.learning_store import (
    DEFAULT_VERSION,
    LearningConflict,
    activate,
    compute_input_hash,
    dimension_detail,
    document_revision,
    enqueue,
    ensure_profile,
    find_profile,
    find_ready_profile,
    item_detail,
    manual_version,
    summary,
)
from app.learning_v2 import DimensionDetail, LearningSummaryV2
from app.models import Document, LearningJob, LearningProfile, LearningVersion
from app.schemas import Page, Schema

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["学习内容"],
    dependencies=[Depends(require_admin)],
)


class JobView(Schema):
    id: str
    profile_id: str
    knowledge_id: str | None = None
    status: str
    attempts: int
    progress: int
    stage: str
    error_code: str | None = None
    safe_error: str | None = None
    result_version_id: str | None = None
    created_at: str
    finished_at: str | None = None


class JobAccepted(Schema):
    job_id: str
    profile_id: str
    reused: bool
    status: str


class VersionResult(Schema):
    profile_id: str
    version_id: str


class JobRequest(Schema):
    document_id: str = ""
    technology_version: str = Field(default="", max_length=50)
    force: bool = False


class DocumentBatchRequest(Schema):
    technology_version: str = Field(default="", max_length=50)
    limit: int = Field(default=20, ge=1, le=200)
    all_nodes: bool = False
    force: bool = False


class BatchResult(Schema):
    total: int
    queued: int
    reused: int
    skipped: int
    job_ids: list[str] = Field(default_factory=list)


class OverrideInput(Schema):
    base_version_id: str = Field(min_length=1, max_length=36)
    overrides: dict[str, dict] = Field(default_factory=dict)


class ActivationInput(Schema):
    version_id: str = Field(min_length=1, max_length=36)


class ItemDetail(Schema):
    item_id: str
    dimension_id: str
    version_id: str
    item: dict
    evidence: list[dict] = Field(default_factory=list)


def job_view(job: LearningJob, knowledge_id: str | None = None) -> JobView:
    return JobView(
        id=job.id,
        profile_id=job.profile_id,
        knowledge_id=knowledge_id,
        status=job.status,
        attempts=job.attempts,
        progress=job.progress,
        stage=job.stage,
        error_code=job.error_code,
        safe_error=job.safe_error,
        result_version_id=job.result_version_id,
        created_at=job.created_at.isoformat(),
        finished_at=job.finished_at.isoformat() if job.finished_at else None,
    )


def _context(session, graph, knowledge_id: str, document_id: str):
    """Resolve and authorise the context; `documentId=all` means global."""

    if not graph.get("Knowledge", knowledge_id):
        raise AppError(404, "KNOWLEDGE_NOT_FOUND", "知识不存在")
    if not document_id or document_id == "all":
        return None, ""
    document = session.get(Document, document_id)
    if document is None or document.deleted_at is not None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "文档不存在")
    if knowledge_id not in (document.knowledge_ids or []):
        raise AppError(404, "CONTEXT_MISMATCH", "该文档不包含此知识")
    return document, document_revision(session, document)


def _generator(request: Request):
    generator = getattr(request.app.state, "learning_generator", None)
    if generator is None:
        raise AppError(503, "MODEL_UNAVAILABLE", "未配置学习内容生成模型")
    return generator


def _digest(
    knowledge_id: str, document: Document | None, revision: str, version: str
) -> str:
    return compute_input_hash(
        knowledge_id=knowledge_id,
        context=document.id if document is not None else "global",
        technology_version=version or DEFAULT_VERSION,
        document_revision=revision,
    )


@router.get(
    "/knowledge/{knowledge_id}/learning",
    response_model=LearningSummary | LearningSummaryV2,
)
def read_learning(
    knowledge_id: str,
    request: Request,
    session: Db,
    document_id: str = Query("", alias="documentId", max_length=36),
    technology_version: str = Query("", alias="technologyVersion", max_length=50),
):
    document, revision = _context(
        session, request.app.state.graph, knowledge_id, document_id
    )
    version = technology_version or DEFAULT_VERSION
    profile = find_profile(
        session, knowledge_id, document.id if document else None, version
    )
    if document is None and (profile is None or profile.active_version_id is None):
        fallback = find_ready_profile(session, knowledge_id, version)
        if fallback is not None:
            profile = fallback
            if fallback.document_id:
                owner = session.get(Document, fallback.document_id)
                if owner is not None and owner.deleted_at is None:
                    document = owner
                    revision = document_revision(session, owner)
    if profile is None:
        profile = ensure_profile(
            session,
            knowledge_id=knowledge_id,
            document_id=document.id if document else None,
            technology_version=version,
        )
        session.commit()
    expected = _digest(knowledge_id, document, revision, version)
    result = summary(session, profile, expected_hash=expected)
    if isinstance(result, LearningSummaryV2) and document is not None:
        from app.learning_links import attach_links

        outline = current_outline(session, document) or latest_outline(session, document.id)
        # No outline still has the document-scoped fallback hierarchy.
        result = attach_links(result, session, request.app.state.graph, document, outline)
    return result


@router.post(
    "/knowledge/{knowledge_id}/learning-jobs",
    status_code=202,
    response_model=JobAccepted,
)
def create_job(knowledge_id: str, body: JobRequest, request: Request, session: Db):
    _generator(request)
    document, revision = _context(
        session, request.app.state.graph, knowledge_id, body.document_id
    )
    version = body.technology_version or DEFAULT_VERSION
    profile = ensure_profile(
        session,
        knowledge_id=knowledge_id,
        document_id=document.id if document else None,
        technology_version=version,
    )
    digest = _digest(knowledge_id, document, revision, version)
    job, created = enqueue(session, profile, digest, requested_by="api")
    session.commit()
    return JobAccepted(
        job_id=job.id, profile_id=profile.id, reused=not created, status=job.status
    )


@router.get("/learning-jobs/{job_id}", response_model=JobView)
def read_job(job_id: str, session: Db):
    job = session.get(LearningJob, job_id)
    if job is None:
        raise AppError(404, "JOB_NOT_FOUND", "学习任务不存在")
    profile = session.get(LearningProfile, job.profile_id)
    return job_view(job, profile.knowledge_id if profile else None)


@router.get(
    "/learning-profiles/{profile_id}/versions/{version_id}/dimensions/{dimension_id}",
    response_model=DimensionDetail,
)
def read_dimension(profile_id: str, version_id: str, dimension_id: str, session: Db):
    """One whole-article dimension, or the comparison catalogue; never generates."""

    profile = session.get(LearningProfile, profile_id)
    if profile is None:
        raise AppError(404, "PROFILE_NOT_FOUND", "学习档案不存在")
    try:
        return dimension_detail(session, profile, version_id, dimension_id)
    except LearningConflict as error:
        raise AppError(409, "DIMENSION_UNAVAILABLE", str(error)) from error


@router.get(
    "/learning-profiles/{profile_id}/versions/{version_id}/items/{item_id}",
    response_model=ItemDetail,
)
def read_item(profile_id: str, version_id: str, item_id: str, session: Db):
    profile = session.get(LearningProfile, profile_id)
    if profile is None:
        raise AppError(404, "PROFILE_NOT_FOUND", "学习档案不存在")
    try:
        item, dimension_id, evidence = item_detail(
            session, profile, version_id, item_id
        )
    except LearningConflict as error:
        raise AppError(409, "VERSION_CONFLICT", str(error)) from error
    return ItemDetail(
        item_id=item.id,
        dimension_id=dimension_id,
        version_id=version_id,
        item=item.model_dump(mode="json"),
        evidence=[entry.model_dump(mode="json") for entry in evidence],
    )


@router.post(
    "/documents/{document_id}/learning-jobs",
    status_code=202,
    response_model=BatchResult,
)
def create_document_jobs(
    document_id: str, body: DocumentBatchRequest, request: Request, session: Db
):
    _generator(request)
    document = session.get(Document, document_id)
    if document is None or document.deleted_at is not None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "文档不存在")
    revision = document_revision(session, document)
    version = body.technology_version or DEFAULT_VERSION
    all_ids = list(dict.fromkeys(document.knowledge_ids or []))
    knowledge_ids = all_ids if body.all_nodes else all_ids[: body.limit]
    queued = reused = current_count = 0
    job_ids: list[str] = []
    for knowledge_id in knowledge_ids:
        profile = ensure_profile(
            session,
            knowledge_id=knowledge_id,
            document_id=document.id,
            technology_version=version,
        )
        digest = _digest(knowledge_id, document, revision, version)
        active = session.get(LearningVersion, profile.active_version_id) if profile.active_version_id else None
        if not body.force and active is not None and active.input_hash == digest:
            current_count += 1
            continue
        job, created = enqueue(session, profile, digest, requested_by="batch")
        queued += int(created)
        reused += int(not created)
        job_ids.append(job.id)
    session.commit()
    return BatchResult(
        total=len(document.knowledge_ids or []),
        queued=queued,
        reused=reused,
        skipped=current_count + max(0, len(all_ids) - len(knowledge_ids)),
        job_ids=job_ids,
    )


@router.get("/documents/{document_id}/learning-jobs", response_model=Page[JobView])
def list_document_jobs(
    document_id: str,
    session: Db,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
    status: str = Query("", max_length=20),
):
    document = session.get(Document, document_id)
    if document is None or document.deleted_at is not None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "文档不存在")
    base = (
        select(LearningJob, LearningProfile.knowledge_id)
        .join(LearningProfile, LearningJob.profile_id == LearningProfile.id)
        .where(LearningProfile.document_id == document_id)
    )
    if status:
        base = base.where(LearningJob.status == status)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = session.execute(
        base.order_by(LearningJob.created_at.desc(), LearningJob.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page[JobView](
        items=[job_view(job, knowledge_id) for job, knowledge_id in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/documents/{document_id}/learning-jobs/latest", response_model=list[JobView])
def latest_document_jobs(document_id: str, session: Db):
    """One authoritative snapshot, excluding superseded attempts and removed nodes."""
    document = session.get(Document, document_id)
    if document is None or document.deleted_at is not None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "文档不存在")
    knowledge_ids = set(document.knowledge_ids or [])
    if not knowledge_ids:
        return []
    ranked = (
        select(
            LearningJob.id.label("job_id"),
            LearningProfile.knowledge_id.label("knowledge_id"),
            func.row_number().over(
                partition_by=LearningProfile.knowledge_id,
                order_by=(LearningJob.created_at.desc(), LearningJob.id.desc()),
            ).label("rank"),
        )
        .join(LearningProfile, LearningJob.profile_id == LearningProfile.id)
        .where(
            LearningProfile.document_id == document_id,
            LearningProfile.knowledge_id.in_(knowledge_ids),
        )
        .subquery()
    )
    rows = session.execute(
        select(LearningJob, ranked.c.knowledge_id)
        .join(ranked, ranked.c.job_id == LearningJob.id)
        .where(ranked.c.rank == 1)
        .order_by(LearningJob.created_at.desc(), LearningJob.id.desc())
    ).all()
    return [job_view(job, knowledge_id) for job, knowledge_id in rows]


@router.patch("/learning-profiles/{profile_id}", response_model=VersionResult)
def patch_profile(profile_id: str, body: OverrideInput, session: Db):
    profile = session.get(LearningProfile, profile_id)
    if profile is None:
        raise AppError(404, "PROFILE_NOT_FOUND", "学习档案不存在")
    try:
        version = manual_version(
            session,
            profile,
            base_version_id=body.base_version_id,
            overrides=body.overrides,
            owner="admin",
        )
    except LearningConflict as error:
        raise AppError(409, "VERSION_CONFLICT", str(error)) from error
    session.commit()
    return VersionResult(profile_id=profile.id, version_id=version.id)


class OutlineUnitView(Schema):
    unit_id: str
    kind: str
    title: str
    order: int
    subject_knowledge_id: str | None = None
    detail_knowledge_id: str | None = None
    section_id: str | None = None
    dimension_id: str | None = None
    placement_reason: str | None = None
    members: int = 0
    children: list["OutlineUnitView"] = Field(default_factory=list)


class DocumentOutlineView(Schema):
    memberships: list[dict[str, Any]] = Field(default_factory=list)
    outline_id: str
    outline_version: int
    input_hash: str
    text_revision_hash: str
    policy_version: str
    active: bool
    created_at: datetime
    counts: dict[str, Any]
    units: list[OutlineUnitView]
    unresolved: list[dict[str, Any]]


OutlineUnitView.model_rebuild()


@router.get(
    "/documents/{document_id}/learning-outline",
    response_model=DocumentOutlineView,
)
def document_outline(document_id: str, session: Db, request: Request):
    """Read the teaching hierarchy from the curriculum and approved source relations."""

    document = session.get(Document, document_id)
    if document is None or document.deleted_at is not None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "文档不存在")
    outline = current_outline(session, document) or latest_outline(session, document.id)
    from app.teaching_hierarchy import teaching_layout

    payload = teaching_layout(session, request.app.state.graph, document, outline)
    if not payload["units"]:
        raise AppError(404, "OUTLINE_NOT_FOUND", "该文档还没有组织快照")
    units = payload.get("units") or []
    memberships = payload.get("memberships") or []
    member_counts: dict[str, int] = {}
    for item in memberships:
        unit_id = item.get("primaryUnitId") or ""
        member_counts[unit_id] = member_counts.get(unit_id, 0) + 1
    by_parent: dict[str | None, list[dict]] = {}
    for unit in units:
        by_parent.setdefault(unit.get("parentUnitId"), []).append(unit)

    def build(unit: dict) -> OutlineUnitView:
        children = sorted(
            by_parent.get(unit["unitId"], []),
            key=lambda child: (child["order"], child["unitId"]),
        )
        return OutlineUnitView(
            unit_id=unit["unitId"],
            kind=unit["kind"],
            title=unit["title"],
            order=unit["order"],
            subject_knowledge_id=unit.get("subjectKnowledgeId"),
            detail_knowledge_id=unit.get("detailKnowledgeId"),
            section_id=unit.get("sectionId"),
            dimension_id=unit.get("dimensionId"),
            placement_reason=unit.get("placementReason"),
            members=member_counts.get(unit["unitId"], 0),
            children=[build(child) for child in children],
        )

    roots = sorted(
        by_parent.get(None, []), key=lambda unit: (unit["order"], unit["unitId"])
    )
    return DocumentOutlineView(
        memberships=memberships,
        outline_id=outline.id if outline else document.id,
        outline_version=outline.outline_version if outline else 0,
        input_hash=outline.input_hash if outline else document.sha256,
        text_revision_hash=outline.text_revision_hash if outline else "",
        policy_version=outline.policy_version if outline else "teaching-hierarchy.v1",
        active=document.active_learning_outline_id == outline.id if outline else True,
        created_at=outline.created_at if outline else document.created_at,
        counts=(outline.quality_report or {}).get("counts", {}) if outline else {"knowledge": len(memberships)},
        units=[build(root) for root in roots],
        unresolved=[
            {
                "knowledgeId": item["knowledgeId"],
                "name": item.get("name", ""),
                "reasonCodes": item.get("reasonCodes", []),
            }
            for item in memberships
            if item.get("role") == "UNRESOLVED"
        ],
    )


@router.post(
    "/learning-profiles/{profile_id}/activations", response_model=VersionResult
)
def activate_version(profile_id: str, body: ActivationInput, session: Db):
    profile = session.get(LearningProfile, profile_id)
    if profile is None:
        raise AppError(404, "PROFILE_NOT_FOUND", "学习档案不存在")
    try:
        activate(session, profile, body.version_id)
    except LearningConflict as error:
        raise AppError(409, "VERSION_CONFLICT", str(error)) from error
    session.commit()
    return VersionResult(profile_id=profile.id, version_id=body.version_id)
