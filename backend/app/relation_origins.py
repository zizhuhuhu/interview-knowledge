"""Read-only provenance for graph presentation; never stored on graph edges."""

from sqlalchemy import select
from sqlalchemy.orm import load_only

from app.models import Document, KnowledgeCandidate


def relation_origins(db, rows: list[dict]) -> dict[str, list[dict]]:
    ids = {row["id"] for row in rows}
    if not ids:
        return {}
    records = db.execute(
        select(KnowledgeCandidate, Document)
        .options(load_only(Document.id, Document.relation_ids))
        .join(Document, Document.id == KnowledgeCandidate.document_id)
        .where(
            KnowledgeCandidate.kind == "RELATION",
            KnowledgeCandidate.status == "APPROVED",
            KnowledgeCandidate.created_knowledge_id.in_(ids),
            Document.deleted_at.is_(None),
        )
        .order_by(Document.id, KnowledgeCandidate.id)
    ).all()
    result = {}
    for candidate, document in records:
        identifier = candidate.created_knowledge_id
        if identifier not in (document.relation_ids or []):
            continue
        entry = {
            "documentId": document.id,
            "origin": candidate.origin,
        }
        entries = result.setdefault(identifier, [])
        if entry not in entries:
            entries.append(entry)
    return result
