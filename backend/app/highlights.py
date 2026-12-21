"""Read source-authored stars independently of model importance scores."""

from sqlalchemy import or_, select

from app.models import Document, KnowledgeCandidate
from app.source_reading import _mentions, markdown_headings

STARS = frozenset("★☆⭐🌟✩✭✮")


class SourceHighlightIndex:
    def __init__(self, segments: list[dict]):
        blocks = []
        self.positions = {}
        self.locators = {}
        self.by_index = {s["index"]: s for s in segments}
        offset = 0
        for segment in segments:
            self.positions[segment["index"]] = offset
            self.locators[offset] = segment.get("locator", "")
            block = segment["text"] + "\n\n"
            blocks.append(block)
            offset += len(block)
        self.headings = markdown_headings("".join(blocks))


def source_highlights(
    name: str, index: SourceHighlightIndex, evidence: list[dict]
) -> list[dict]:
    headings, positions, locators = index.headings, index.positions, index.locators
    dedicated = [h for h in headings if _mentions(h.title, name)]
    selected = dedicated
    if not selected:
        selected = []
        for item in evidence:
            segment_index = item.get("segmentIndex")
            if segment_index not in positions:
                continue
            segment = index.by_index[segment_index]
            quote = item.get("quote", "")
            position = positions[segment_index] + max(0, segment["text"].find(quote))
            enclosing = [h for h in headings if h.start <= position < h.end]
            if enclosing:
                selected.append(max(enclosing, key=lambda h: h.depth))
    result = []
    for heading in headings:
        if not STARS.intersection(heading.title):
            continue
        if any(heading.start <= chosen.start < heading.end for chosen in selected):
            preceding = max((p for p in locators if p <= heading.start), default=0)
            result.append(
                {"heading": heading.title, "locator": locators.get(preceding, "")}
            )
    return result


def knowledge_highlights(
    db, nodes: list[dict], document_id: str = ""
) -> dict[str, list[dict]]:
    """Two batched queries; source bodies are loaded once per document, not node."""
    ids = {node["id"] for node in nodes}
    if not ids:
        return {}
    query = select(KnowledgeCandidate).where(
        KnowledgeCandidate.kind == "CONCEPT",
        KnowledgeCandidate.status == "APPROVED",
        or_(
            KnowledgeCandidate.created_knowledge_id.in_(ids),
            KnowledgeCandidate.matched_id.in_(ids),
        ),
    )
    if document_id:
        query = query.where(KnowledgeCandidate.document_id == document_id)
    candidates = db.scalars(query).all()
    doc_ids = {c.document_id for c in candidates}
    if not doc_ids:
        return {}
    documents = {
        d.id: d
        for d in db.scalars(
            select(Document).where(
                Document.id.in_(doc_ids), Document.deleted_at.is_(None)
            )
        )
    }
    grouped = {}
    for candidate in candidates:
        node_id = candidate.created_knowledge_id or candidate.matched_id
        if node_id not in ids or candidate.document_id not in documents:
            continue
        document = documents[candidate.document_id]
        if node_id not in (document.knowledge_ids or []):
            continue
        grouped.setdefault((node_id, document.id), []).extend(candidate.evidence or [])
    by_id = {node["id"]: node for node in nodes}
    indexes = {
        doc_id: SourceHighlightIndex(document.segments or [])
        for doc_id, document in documents.items()
    }
    result = {}
    for (node_id, doc_id), evidence in grouped.items():
        document = documents[doc_id]
        marks = source_highlights(by_id[node_id]["name"], indexes[doc_id], evidence)
        result.setdefault(node_id, []).extend(
            {"documentId": doc_id, "documentName": document.name, **mark}
            for mark in marks
        )
    return result
