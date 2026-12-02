"""Durable task enqueueing shared by the upload API and the worker.

A document has two sequential jobs: TEXT (body extraction) and EXTRACT (model
candidates). They live in one table so the lease/retry rules stay identical.
"""

from sqlalchemy import select

from app.models import Document, ParseTask, utcnow


def enqueue(db, document: Document, kind: str = "TEXT") -> ParseTask:
    assert kind in {"TEXT", "EXTRACT"}
    existing = db.scalar(
        select(ParseTask)
        .where(
            ParseTask.document_id == document.id,
            ParseTask.kind == kind,
            ParseTask.status.in_(["QUEUED", "RUNNING"]),
        )
        .with_for_update()
    )
    if existing:
        return existing
    task = ParseTask(document_id=document.id, kind=kind)
    db.add(task)
    document.updated_at = utcnow()
    if kind == "TEXT":
        document.status, document.stage, document.error = "QUEUED", "等待提取正文", None
        document.progress = 0
    else:
        document.extraction_status, document.extraction_error = "QUEUED", None
        document.stage = "等待识别技术概念"
    db.flush()
    return task
