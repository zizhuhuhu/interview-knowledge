"""Review endpoints for model-extracted candidates.

The public graph is only touched here, behind an explicit administrator action.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from neo4j.exceptions import Neo4jError
from pydantic import Field
from sqlalchemy import func, select

from app.auth import Admin, require_admin
from app.dependencies import Db
from app.errors import AppError
from app.graph import GraphRepository
from app.models import Document, KnowledgeCandidate, utcnow
from app.review import approve, audit, reject
from app.schemas import Page, Schema

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["候选审阅"],
    dependencies=[Depends(require_admin)],
)


class CandidateView(Schema):
    id: str
    document_id: str
    kind: str
    name: str
    payload: dict
    evidence: list[dict]
    importance: float
    origin: str = "EXTRACT"
    level: int = 0
    status: str
    matched: bool
    matched_id: str | None
    reason: str | None
    created_at: str
    reviewed_at: str | None


class ApproveInput(Schema):
    # Approval is ingestion: the UI has no separate publish step. The flag stays so
    # an automated caller can still stage an approval as a draft.
    publish: bool = True


class RejectInput(Schema):
    reason: str = Field(default="", max_length=500)


class BulkResult(Schema):
    approved: int
    skipped: int = 0
    blocked: list[dict] = Field(default_factory=list)


def graph(request: Request) -> GraphRepository:
    return request.app.state.graph


Graph = Annotated[GraphRepository, Depends(graph)]


def candidate_view(candidate: KnowledgeCandidate) -> CandidateView:
    return CandidateView(
        id=candidate.id,
        document_id=candidate.document_id,
        kind=candidate.kind,
        name=candidate.name,
        payload=candidate.payload or {},
        evidence=candidate.evidence or [],
        importance=candidate.importance or 0.0,
        origin=candidate.origin or "EXTRACT",
        level=candidate.level or 0,
        status=candidate.status,
        matched=bool(candidate.matched_id or candidate.created_knowledge_id),
        matched_id=candidate.matched_id or candidate.created_knowledge_id,
        reason=candidate.reason,
        created_at=candidate.created_at.isoformat() + "Z",
        reviewed_at=candidate.reviewed_at.isoformat() + "Z"
        if candidate.reviewed_at
        else None,
    )


def load_document(db, document_id: str) -> Document:
    document = db.get(Document, document_id)
    if document is None or document.deleted_at:
        raise AppError(404, "NOT_FOUND", "文档不存在")
    return document


def load_candidate(db, candidate_id: str, *, lock: bool = False) -> KnowledgeCandidate:
    query = select(KnowledgeCandidate).where(KnowledgeCandidate.id == candidate_id)
    if lock:
        query = query.with_for_update()
    candidate = db.scalar(query)
    if candidate is None:
        raise AppError(404, "NOT_FOUND", "候选不存在")
    return candidate


@router.get("/documents/{document_id}/candidates")
def list_candidates(
    document_id: str,
    db: Db,
    status: str = "PENDING",
    kind: str = "",
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=200)] = 100,
) -> Page[CandidateView]:
    load_document(db, document_id)
    filters = [KnowledgeCandidate.document_id == document_id]
    if status:
        filters.append(KnowledgeCandidate.status == status)
    if kind:
        filters.append(KnowledgeCandidate.kind == kind)
    total = db.scalar(
        select(func.count()).select_from(KnowledgeCandidate).where(*filters)
    )
    rows = db.scalars(
        select(KnowledgeCandidate)
        .where(*filters)
        .order_by(
            KnowledgeCandidate.kind,
            KnowledgeCandidate.importance.desc(),
            KnowledgeCandidate.created_at,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page(
        items=[candidate_view(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/candidates/{candidate_id}/approve")
def approve_one(
    candidate_id: str,
    payload: ApproveInput,
    db: Db,
    repo: Graph,
    actor: Admin,
) -> CandidateView:
    candidate = load_candidate(db, candidate_id, lock=True)
    if candidate.status == "REJECTED":
        raise AppError(409, "CANDIDATE_REJECTED", "该候选已被驳回，请重新抽取")
    document = load_document(db, candidate.document_id)
    if candidate.status == "PENDING":
        approve(
            db,
            repo,
            document,
            candidate,
            publish=payload.publish,
            actor_id=actor.user.id,
        )
        audit(
            db,
            actor.user.id,
            f"candidate.approve.{candidate.kind.lower()}",
            candidate.id,
        )
    db.commit()
    return candidate_view(candidate)


@router.post("/candidates/{candidate_id}/reject")
def reject_one(
    candidate_id: str,
    payload: RejectInput,
    db: Db,
    actor: Admin,
) -> CandidateView:
    candidate = load_candidate(db, candidate_id, lock=True)
    if candidate.status == "APPROVED":
        raise AppError(409, "CANDIDATE_APPROVED", "该候选已确认入库，不能驳回")
    reject(db, candidate, reason=payload.reason)
    audit(db, actor.user.id, f"candidate.reject.{candidate.kind.lower()}", candidate.id)
    db.commit()
    return candidate_view(candidate)


@router.post("/documents/{document_id}/candidates/approve")
def approve_all(
    document_id: str,
    payload: ApproveInput,
    db: Db,
    repo: Graph,
    actor: Admin,
) -> BulkResult:
    """Approve every pending concept and text-backed relation in one go.

    Semantic expansion relations are deliberately skipped: they are inferred from
    definitions rather than quoted from a sentence, so each one needs its own
    decision.
    """
    document = load_document(db, document_id)
    skipped = db.scalar(
        select(func.count())
        .select_from(KnowledgeCandidate)
        .where(
            KnowledgeCandidate.document_id == document_id,
            KnowledgeCandidate.status == "PENDING",
            KnowledgeCandidate.origin == "EXPAND",
        )
    )
    pending = db.scalars(
        select(KnowledgeCandidate.id)
        .where(
            KnowledgeCandidate.document_id == document_id,
            KnowledgeCandidate.status == "PENDING",
            KnowledgeCandidate.origin != "EXPAND",
        )
        .order_by(
            KnowledgeCandidate.kind,
            KnowledgeCandidate.importance.desc(),
            KnowledgeCandidate.created_at,
        )
    ).all()
    approved, blocked = 0, []
    for candidate_id in pending:
        candidate = load_candidate(db, candidate_id, lock=True)
        if candidate.status != "PENDING":
            continue
        try:
            approve(
                db,
                repo,
                document,
                candidate,
                publish=payload.publish,
                actor_id=actor.user.id,
            )
            # The graph write is already committed by GraphRepository, so commit the
            # record with it. One bad candidate must not roll back the whole batch.
            db.commit()
            approved += 1
        except AppError as error:
            db.rollback()
            if error.code == "DUPLICATE_RELATION":
                # The graph already holds this edge; close the candidate instead of
                # leaving it pending forever.
                again = load_candidate(db, candidate_id, lock=True)
                again.status = "REJECTED"
                again.reason = "相同关系已存在，已自动去重"
                again.reviewed_at = utcnow()
                db.commit()
            blocked.append(
                {"id": candidate.id, "name": candidate.name, "message": error.message}
            )
        except Neo4jError:
            db.rollback()
            blocked.append(
                {
                    "id": candidate.id,
                    "name": candidate.name,
                    "message": "图谱写入冲突，已跳过",
                }
            )
    if approved:
        audit(db, actor.user.id, "candidate.approve.bulk", document_id)
        db.commit()
    return BulkResult(approved=approved, skipped=skipped or 0, blocked=blocked)
