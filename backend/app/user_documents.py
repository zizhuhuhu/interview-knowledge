"""Member-owned resumes, explicitly separate from public knowledge ingestion."""
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import delete, func, or_, select
from app.auth import Admin, origin_check
from app.dependencies import Db
from app.errors import AppError
from app.extractors import validate_container, ExtractionError, extract_text
from app.members import current_member
from app.models import (
    AuditLog,
    Member,
    ResumeAnalysis,
    ResumeParseTask,
    UserDocument,
    utcnow,
)
from app.object_storage import backend_for, put, cleanup, remove, materialized, file_response
from app.resume_matching import sync_resume_analysis_if_stale
from app.resume_worker import enqueue_resume_parse

router = APIRouter(tags=["个人简历"])
CurrentMember = Annotated[Member, Depends(current_member)]
USER = "/api/v1/user/documents"
ADMIN = "/api/v1/admin/user-documents"
MAX_SIZE = 20 * 1024 * 1024


class ResumeView(BaseModel):
    id: str
    name: str
    byteSize: int
    status: str
    storage: str
    createdAt: str
    parseStatus: str = "NOT_PARSED"
    parseStage: str = ""
    parseProgress: int = 0
    parseError: str | None = None
    parsedAt: str | None = None
    matchedKnowledgeCount: int = 0
    extractedSkillCount: int = 0
    ownerId: str | None = None
    ownerName: str | None = None
    ownerEmail: str | None = None


class ResumePage(BaseModel):
    items: list[ResumeView]
    total: int


class ResumeAnalysisView(BaseModel):
    resumeId: str
    name: str
    parseStatus: str
    parseStage: str
    parseProgress: int
    parseError: str | None = None
    parsedAt: str | None = None
    version: int = 0
    extractionMode: str = ""
    modelName: str = ""
    redactionSummary: dict = {}
    redactedSegments: list[dict] = []
    structuredProfile: dict = {}
    extractedSkills: list[dict] = []
    matchedKnowledgeIds: list[str] = []
    unmatchedSkills: list[dict] = []


def _analysis_counts(db, resume_ids: list[str]) -> dict[str, tuple[int, int]]:
    if not resume_ids:
        return {}
    rows = db.scalars(
        select(ResumeAnalysis).where(ResumeAnalysis.resume_id.in_(resume_ids))
    ).all()
    return {
        item.resume_id: (
            len(item.matched_knowledge_ids or []),
            len(item.extracted_skills or []),
        )
        for item in rows
    }


def view(row, owner=None, *, counts: tuple[int, int] = (0, 0)):
    matched_count, skill_count = counts
    return ResumeView(
        id=row.id,
        name=row.original_name,
        byteSize=row.byte_size,
        status=row.status,
        storage=row.storage_backend,
        createdAt=row.created_at.isoformat() + "Z",
        parseStatus=row.parse_status or "NOT_PARSED",
        parseStage=row.parse_stage or "",
        parseProgress=row.parse_progress or 0,
        parseError=row.parse_error,
        parsedAt=row.parsed_at.isoformat() + "Z" if row.parsed_at else None,
        matchedKnowledgeCount=matched_count,
        extractedSkillCount=skill_count,
        ownerId=owner.id if owner else None,
        ownerName=owner.display_name if owner else None,
        ownerEmail=owner.email if owner else None,
    )


def get(db, identifier, owner_id=None, *, lock=False, include_pending=False):
    query = select(UserDocument).where(UserDocument.id == identifier)
    if owner_id is not None:
        query = query.where(UserDocument.user_id == owner_id)
    if not include_pending:
        query = query.where(UserDocument.deleted_at.is_(None))
    if lock:
        query = query.with_for_update()
    row = db.scalar(query)
    if not row:
        raise AppError(404, "NOT_FOUND", "简历不存在")
    return row


@router.get(USER)
def list_resumes(db: Db, user: CurrentMember) -> ResumePage:
    rows = db.scalars(select(UserDocument).where(UserDocument.user_id == user.id)
        .order_by(UserDocument.created_at.desc(), UserDocument.id)).all()
    counts = _analysis_counts(db, [row.id for row in rows])
    return ResumePage(
        items=[view(row, counts=counts.get(row.id, (0, 0))) for row in rows],
        total=len(rows),
    )


@router.post(USER, status_code=201, max_body_size=22*1024*1024,
             form_limits={"max_files": 1, "max_fields": 0, "max_part_size": 5000})
def upload(request: Request, db: Db, user: CurrentMember,
           file: Annotated[UploadFile, File()]) -> ResumeView:
    origin_check(request)
    cfg = request.app.state.settings
    name = (file.filename or "").replace("\\", "/").split("/")[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in {".pdf", ".docx"} or len(name) > 200:
        raise AppError(422, "FILE_TYPE_UNSUPPORTED", "仅支持 PDF、DOCX 简历")
    identifier = str(uuid4())
    key = identifier + suffix
    storage = backend_for(cfg)
    uploaded = False
    try:
        with TemporaryDirectory(prefix="zhixu-resume-") as folder:
            path = Path(folder) / key
            size, digest = 0, hashlib.sha256()
            with path.open("xb") as output:
                while chunk := file.file.read(1024*1024):
                    size += len(chunk)
                    if size > MAX_SIZE:
                        raise AppError(413, "FILE_TOO_LARGE", "简历不能超过 20 MB")
                    digest.update(chunk)
                    output.write(chunk)
            if not size:
                raise AppError(422, "EMPTY_FILE", "简历不能为空")
            try:
                validate_container(path, suffix)
            except ExtractionError as exc:
                raise AppError(422, "INVALID_FILE", str(exc)) from exc
            put(cfg, "resume", key, path, storage)
            uploaded = True
        row = UserDocument(id=identifier, user_id=user.id, original_name=name, object_key=key,
            storage_backend=storage, byte_size=size, sha256=digest.hexdigest(), status="UPLOADED")
        db.add(row)
        db.flush()
        enqueue_resume_parse(db, row)
        result = view(row)
        db.commit()
        return result
    except Exception:
        db.rollback()
        if uploaded:
            cleanup(cfg, "resume", key, storage)
        raise
    finally:
        file.file.close()


def download(request, db, row, actor=None):
    result = file_response(request.app.state.settings, "resume", row.object_key, row.storage_backend, row.original_name)
    if actor:
        db.add(AuditLog(actor_id=actor.user.id, action="resume.download", resource_id=row.id))
        db.commit()
    return result


@router.get(USER + "/{identifier}/file")
def user_file(identifier: str, request: Request, db: Db, user: CurrentMember):
    return download(request, db, get(db, identifier, user.id))


def preview(request, db, row, actor=None):
    # DOCX preview is plain text only; never sends personal content to a model.
    try:
        with materialized(request.app.state.settings, "resume", row.object_key, row.storage_backend) as path:
            segments = extract_text(path)
    except ExtractionError as exc:
        raise AppError(422, "PREVIEW_FAILED", str(exc)) from exc
    if actor:
        db.add(AuditLog(actor_id=actor.user.id, action="resume.preview", resource_id=row.id))
        db.commit()
    return {"text": "\n".join(str(item.get("text", "")) for item in segments)}


@router.get(USER + "/{identifier}/preview")
def user_preview(identifier: str, request: Request, db: Db, user: CurrentMember):
    return preview(request, db, get(db, identifier, user.id))


@router.post(USER + "/{identifier}/parse", status_code=202)
def trigger_parse(
    identifier: str, request: Request, db: Db, user: CurrentMember
) -> ResumeView:
    origin_check(request)
    row = get(db, identifier, user.id, lock=True)
    if row.status == "DELETE_PENDING":
        raise AppError(409, "RESUME_DELETING", "简历正在删除中，无法解析")
    enqueue_resume_parse(db, row)
    counts = _analysis_counts(db, [row.id]).get(row.id, (0, 0))
    result = view(row, counts=counts)
    db.commit()
    return result


@router.get(USER + "/{identifier}/analysis")
def user_analysis(
    identifier: str, request: Request, db: Db, user: CurrentMember
) -> ResumeAnalysisView:
    row = get(db, identifier, user.id)
    analysis = db.scalar(
        select(ResumeAnalysis).where(
            ResumeAnalysis.resume_id == row.id,
            ResumeAnalysis.user_id == user.id,
        )
    )
    if (row.parse_status or "NOT_PARSED") == "PARSED" and analysis is not None:
        sync_resume_analysis_if_stale(
            db, getattr(request.app.state, "graph", None), analysis
        )
    return ResumeAnalysisView(
        resumeId=row.id,
        name=row.original_name,
        parseStatus=row.parse_status or "NOT_PARSED",
        parseStage=row.parse_stage or "",
        parseProgress=row.parse_progress or 0,
        parseError=row.parse_error,
        parsedAt=row.parsed_at.isoformat() + "Z" if row.parsed_at else None,
        version=analysis.version if analysis else 0,
        extractionMode=analysis.extraction_mode if analysis else "",
        modelName=analysis.model_name if analysis else "",
        redactionSummary=analysis.redaction_summary if analysis else {},
        redactedSegments=analysis.redacted_segments if analysis else [],
        structuredProfile=analysis.structured_profile if analysis else {},
        extractedSkills=analysis.extracted_skills if analysis else [],
        matchedKnowledgeIds=analysis.matched_knowledge_ids if analysis else [],
        unmatchedSkills=analysis.unmatched_skills if analysis else [],
    )


def delete_resume(request, db, row, actor=None):
    # Persist tombstone before external deletion; failed cleanup remains retryable.
    row.deleted_at = row.deleted_at or utcnow()
    row.status = "DELETE_PENDING"
    identifier, key, storage = row.id, row.object_key, row.storage_backend
    if actor:
        db.add(AuditLog(actor_id=actor.user.id, action="resume.delete", resource_id=identifier))
    db.commit()
    remove(request.app.state.settings, "resume", key, storage)
    db.execute(delete(ResumeParseTask).where(ResumeParseTask.resume_id == identifier))
    db.execute(delete(ResumeAnalysis).where(ResumeAnalysis.resume_id == identifier))
    db.delete(row)
    db.commit()


@router.delete(USER + "/{identifier}", status_code=204)
def user_delete(identifier: str, request: Request, db: Db, user: CurrentMember):
    origin_check(request)
    delete_resume(request, db, get(db, identifier, user.id, lock=True, include_pending=True))


@router.get(ADMIN)
def admin_list(
    db: Db,
    actor: Admin,
    q: str = "",
    page: int = 1,
    fileType: Literal["ALL", "PDF", "DOCX"] = "ALL",
    status: Literal["ALL", "UPLOADED", "DELETE_PENDING"] = "ALL",
    dateFrom: datetime | None = None,
    dateTo: datetime | None = None,
) -> ResumePage:
    page = max(1, page)
    query = select(UserDocument, Member).join(Member, UserDocument.user_id == Member.id)
    if q.strip():
        term = q.strip()[:254]
        query = query.where(or_(UserDocument.original_name.contains(term, autoescape=True),
            Member.email.contains(term, autoescape=True), Member.display_name.contains(term, autoescape=True)))
    if fileType == "PDF":
        query = query.where(func.lower(UserDocument.original_name).like("%.pdf"))
    elif fileType == "DOCX":
        query = query.where(func.lower(UserDocument.original_name).like("%.docx"))
    def utc_naive(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    if dateFrom and dateTo and utc_naive(dateFrom) >= utc_naive(dateTo):
        raise AppError(422, "INVALID_DATE_RANGE", "结束日期必须晚于开始日期")
    if dateFrom:
        query = query.where(UserDocument.created_at >= utc_naive(dateFrom))
    if dateTo:
        query = query.where(UserDocument.created_at < utc_naive(dateTo))
    if status != "ALL":
        query = query.where(UserDocument.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(UserDocument.created_at.desc(), UserDocument.id)
        .offset((page-1)*20).limit(20)).all()
    return ResumePage(items=[view(row, owner) for row, owner in rows], total=total)


@router.get(ADMIN + "/{identifier}/file")
def admin_file(identifier: str, request: Request, db: Db, actor: Admin):
    return download(request, db, get(db, identifier), actor)


@router.get(ADMIN + "/{identifier}/preview")
def admin_preview(identifier: str, request: Request, db: Db, actor: Admin):
    return preview(request, db, get(db, identifier), actor)


@router.delete(ADMIN + "/{identifier}", status_code=204)
def admin_delete(identifier: str, request: Request, db: Db, actor: Admin):
    delete_resume(request, db, get(db, identifier, lock=True, include_pending=True), actor)
