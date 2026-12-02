import hashlib
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import defer

from app.auth import Admin, require_admin
from app.catalog import PageNumber, PageSize, Search
from app.dependencies import Db
from app.errors import AppError
from app.extractors import (
    SUPPORTED_SUFFIXES,
    ExtractionError,
    label_for,
    validate_container,
)
from app.models import AuditLog, Document, KnowledgeCandidate, ParseTask, utcnow
from app.schemas import DocumentView, Page, Schema, TaskView
from app.tasks import enqueue

router = APIRouter(
    prefix="/api/v1/admin/documents",
    tags=["文档与任务"],
    dependencies=[Depends(require_admin)],
)
MAX_FILE_SIZE = 20 * 1024 * 1024
FORMAT_HINT = "、".join(label_for(suffix) for suffix in sorted(SUPPORTED_SUFFIXES))


def document_view(document: Document) -> DocumentView:
    size = (
        f"{document.byte_size / 1024:.1f} KB"
        if document.byte_size < 1024 * 1024
        else f"{document.byte_size / 1024 / 1024:.1f} MB"
    )
    return DocumentView(
        id=document.id,
        name=document.name,
        type=label_for(Path(document.original_name).suffix.lower()),
        size=size,
        byte_size=document.byte_size,
        scope=document.scope,
        description=document.description,
        status=document.status,
        stage=document.stage,
        progress=document.progress,
        segments=document.segment_count,
        created_at=document.created_at.isoformat() + "Z",
        error=document.error,
        knowledge_ids=document.knowledge_ids,
        relation_ids=document.relation_ids,
        extraction_status=document.extraction_status,
        extraction_error=document.extraction_error,
        extraction_progress=document.extraction_progress,
        processed_segments=document.processed_segments,
    )


def get_document(
    db, resource_id: str, *, lock: bool = False, full: bool = False
) -> Document:
    query = select(Document).where(
        Document.id == resource_id, Document.deleted_at.is_(None)
    )
    if not full:
        # The segments payload can be hundreds of KB; never load it by default.
        query = query.options(defer(Document.segments))
    if lock:
        query = query.with_for_update()
    document = db.scalar(query)
    if not document:
        raise AppError(404, "NOT_FOUND", "文档不存在")
    return document


def safe_path(request: Request, key: str) -> Path:
    root = request.app.state.settings.upload_dir.resolve()
    path = (root / key).resolve()
    if path.parent != root:
        raise AppError(500, "FILE_PATH_ERROR", "文件路径异常")
    return path


def reset_extraction(db, document: Document) -> None:
    """New text invalidates unreviewed candidates from the previous parse."""
    db.execute(
        delete(KnowledgeCandidate).where(
            KnowledgeCandidate.document_id == document.id,
            KnowledgeCandidate.status.in_(["PENDING", "SKIPPED"]),
        )
    )
    document.extraction_status, document.extraction_error = "NOT_RUN", None
    document.extracted_at = None


@router.get("")
def list_documents(
    db: Db,
    page: PageNumber = 1,
    page_size: PageSize = 100,
    q: Search = "",
    status: str = "",
) -> Page[DocumentView]:
    filters = [Document.deleted_at.is_(None)]
    if q:
        filters.append(Document.name.contains(q, autoescape=True))
    if status:
        filters.append(Document.status == status)
    total = db.scalar(select(func.count()).select_from(Document).where(*filters))
    rows = db.scalars(
        select(Document)
        .where(*filters)
        .options(defer(Document.segments))
        .order_by(Document.created_at.desc(), Document.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page(
        items=[document_view(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post(
    "",
    status_code=201,
    max_body_size=22 * 1024 * 1024,
    form_limits={"max_files": 1, "max_fields": 4, "max_part_size": 5000},
)
def upload_document(
    request: Request,
    db: Db,
    actor: Admin,
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(max_length=200)] = "",
    scope: Annotated[str, Form(max_length=100)] = "Java 后端校招",
    description: Annotated[str, Form(max_length=2000)] = "",
) -> DocumentView:
    original_name = (file.filename or "").replace("\\", "/").split("/")[-1]
    suffix = Path(original_name).suffix.lower()
    if suffix == ".doc":
        raise AppError(422, "FILE_TYPE_UNSUPPORTED", "旧版 DOC 请另存为 DOCX 后上传")
    if (
        suffix not in SUPPORTED_SUFFIXES
        or not original_name
        or len(original_name) > 200
    ):
        raise AppError(422, "FILE_TYPE_UNSUPPORTED", f"支持的格式：{FORMAT_HINT}")
    identifier = str(uuid4())
    path = safe_path(request, identifier + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    count, digest = 0, hashlib.sha256()
    try:
        with path.open("xb") as target:
            while chunk := file.file.read(1024 * 1024):
                count += len(chunk)
                if count > MAX_FILE_SIZE:
                    raise AppError(413, "FILE_TOO_LARGE", "文件不能超过 20 MB")
                target.write(chunk)
                digest.update(chunk)
        if count == 0:
            raise AppError(422, "EMPTY_FILE", "文件为空")
        try:
            validate_container(path, suffix)
        except ExtractionError as exc:
            raise AppError(422, "INVALID_FILE", str(exc)) from exc
        title = name.strip() or original_name
        if not Path(title).suffix:
            title += suffix
        if len(title) > 200:
            raise AppError(422, "NAME_TOO_LONG", "文档名称过长")
        document = Document(
            id=identifier,
            name=title,
            original_name=original_name,
            scope=scope.strip(),
            description=description,
            object_key=path.name,
            byte_size=count,
            sha256=digest.hexdigest(),
            uploaded_by=actor.user.id,
        )
        db.add(document)
        db.flush()
        enqueue(db, document)
        db.add(
            AuditLog(
                actor_id=actor.user.id, action="document.upload", resource_id=identifier
            )
        )
        db.commit()
        return document_view(document)
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    finally:
        file.file.close()


@router.get("/{resource_id}")
def document_detail(resource_id: str, db: Db) -> DocumentView:
    return document_view(get_document(db, resource_id))


class SegmentPage(Schema):
    items: list[dict]
    total: int
    page: int
    page_size: int


@router.get("/{resource_id}/segments")
def document_segments(
    resource_id: str, db: Db, page: PageNumber = 1, page_size: PageSize = 20
) -> SegmentPage:
    segments = get_document(db, resource_id, full=True).segments
    return SegmentPage(
        items=segments[(page - 1) * page_size : page * page_size],
        total=len(segments),
        page=page,
        page_size=page_size,
    )


@router.get("/{resource_id}/file")
def download_document(resource_id: str, request: Request, db: Db) -> FileResponse:
    document = get_document(db, resource_id)
    path = safe_path(request, document.object_key)
    if not path.is_file():
        raise AppError(404, "FILE_NOT_FOUND", "原文件不存在")
    return FileResponse(
        path, filename=document.original_name, media_type="application/octet-stream"
    )


@router.post("/{resource_id}/parse", status_code=202)
def parse_document(resource_id: str, db: Db, actor: Admin) -> TaskView:
    document = get_document(db, resource_id, lock=True)
    reset_extraction(db, document)
    task = enqueue(db, document)
    db.add(
        AuditLog(
            actor_id=actor.user.id, action="document.parse", resource_id=resource_id
        )
    )
    db.commit()
    return TaskView(
        id=task.id,
        document_id=task.document_id,
        status=task.status,
        attempts=task.attempts,
        error=task.error,
        kind=task.kind,
    )


@router.post("/{resource_id}/extract", status_code=202)
def extract_document(
    resource_id: str, request: Request, db: Db, actor: Admin
) -> TaskView:
    """Queue model extraction. Never writes the graph by itself."""
    if not request.app.state.settings.llm_configured:
        raise AppError(503, "MODEL_NOT_CONFIGURED", "未配置模型服务，无法抽取知识")
    document = get_document(db, resource_id, lock=True)
    if document.status != "TEXT_READY":
        raise AppError(409, "DOCUMENT_NOT_READY", "请等待正文提取完成后再抽取知识")
    task = enqueue(db, document, "EXTRACT")
    db.add(
        AuditLog(
            actor_id=actor.user.id, action="document.extract", resource_id=resource_id
        )
    )
    db.commit()
    return TaskView(
        id=task.id,
        document_id=task.document_id,
        status=task.status,
        attempts=task.attempts,
        error=task.error,
        kind=task.kind,
    )


@router.get("/{resource_id}/tasks")
def document_tasks(
    resource_id: str, db: Db, page: PageNumber = 1, page_size: PageSize = 20
) -> Page[TaskView]:
    get_document(db, resource_id)
    total = db.scalar(
        select(func.count())
        .select_from(ParseTask)
        .where(ParseTask.document_id == resource_id)
    )
    tasks = db.scalars(
        select(ParseTask)
        .where(ParseTask.document_id == resource_id)
        .order_by(ParseTask.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page(
        items=[
            TaskView(
                id=t.id,
                document_id=t.document_id,
                status=t.status,
                attempts=t.attempts,
                error=t.error,
            )
            for t in tasks
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.delete("/{resource_id}", status_code=204)
def delete_document(resource_id: str, db: Db, actor: Admin) -> None:
    document = get_document(db, resource_id, lock=True)
    active = db.scalar(
        select(ParseTask.id).where(
            ParseTask.document_id == resource_id, ParseTask.status == "RUNNING"
        )
    )
    if active:
        raise AppError(409, "DOCUMENT_PROCESSING", "请等待当前任务结束后删除")
    document.deleted_at = utcnow()
    queued = db.scalars(
        select(ParseTask).where(
            ParseTask.document_id == resource_id, ParseTask.status == "QUEUED"
        )
    ).all()
    for task in queued:
        task.status = "CANCELLED"
    db.add(
        AuditLog(
            actor_id=actor.user.id, action="document.delete", resource_id=resource_id
        )
    )
    db.commit()
