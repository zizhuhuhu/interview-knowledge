"""Candidate review: the only path from model output into the public graph.

A candidate is approved by an administrator, never automatically. Relations are
only written when both endpoints already exist, so a document cannot invent a
public relationship between two unapproved concepts.
"""

import re
from uuid import uuid4

from app.errors import AppError
from app.graph import GraphRepository
from app.models import AuditLog, Document, KnowledgeCandidate, utcnow
from app.schemas import KnowledgeInput, RelationInput, SourceInput

SOURCE_TYPE = "上传文档"


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fa5.:-]+", "-", value.strip().lower())
    return cleaned.strip("-")[:200] or "concept"


def ensure_document_source(
    graph: GraphRepository, document: Document, actor_id: str
) -> str:
    """One Source node per document, so approved knowledge always cites origin."""
    if document.source_id:
        return document.source_id
    locator = f"文档 {document.id}"
    existing = graph.find_source_by_locator(locator)
    if existing:
        document.source_id = existing
        return existing
    source_id = str(uuid4())
    graph.save_source(
        source_id,
        SourceInput(
            title=document.name[:200],
            publisher="上传文档",
            type=SOURCE_TYPE,
            url="",
            locator=locator,
        ),
        actor_id,
        True,
    )
    document.source_id = source_id
    return source_id


def semantic_key(
    graph: GraphRepository, candidate: KnowledgeCandidate, document: Document
) -> tuple[str, str | None]:
    """Pick a semantic key, and detect when the model reused one for another node.

    The model sometimes gives two concepts the same key (``mysql:b_plus_tree`` for
    both "B+树" and "B+ 树"). Reusing the key would violate the unique constraint,
    so a key that already belongs to a node is reported as an existing node and the
    candidate is linked to it instead of creating a duplicate.
    """
    payload = candidate.payload or {}
    base = " ".join(str(payload.get("semanticKey") or "").split())[:255]
    if base:
        existing = graph.match_knowledge([base]).get(base.lower())
        return base, existing
    derived = f"doc:{_slug(document.name)}:{_slug(candidate.name)}"[:255]
    if graph.match_knowledge([derived]).get(derived.lower()):
        derived = f"{derived}:{candidate.id[:8]}"
    return derived, None


def _endpoint_id(graph: GraphRepository, name: str) -> str:
    key = " ".join(name.split()).lower()
    return graph.match_knowledge([key]).get(key, "")


def approve(
    db,
    graph: GraphRepository,
    document: Document,
    candidate: KnowledgeCandidate,
    *,
    publish: bool,
    actor_id: str,
) -> str:
    """Write one approved candidate and return the created graph id."""
    if candidate.created_knowledge_id:
        return candidate.created_knowledge_id
    source_id = ensure_document_source(graph, document, actor_id)
    payload = candidate.payload or {}

    if candidate.kind == "CONCEPT":
        key, existing = (None, None)
        if not candidate.matched_id:
            key, existing = semantic_key(graph, candidate, document)
        if candidate.matched_id:
            knowledge_id = candidate.matched_id
        elif existing:
            # The model reused a semantic key: the node already exists, so link it
            # and keep this candidate's name resolvable for later relations.
            knowledge_id = existing
            candidate.matched_id = existing
            graph.add_alias(existing, candidate.name, actor_id)
        else:
            knowledge_id = str(uuid4())
            graph.save_knowledge(
                knowledge_id,
                KnowledgeInput(
                    name=candidate.name,
                    semantic_key=key,
                    aliases=payload.get("aliases", "")[:500],
                    scope=(document.scope or "Java")[:100],
                    topic=payload.get("topic", "")[:100],
                    summary=payload.get("summary") or candidate.name,
                    content="",
                    applicability="",
                    source_id=source_id,
                    status="PUBLISHED" if publish else "DRAFT",
                ),
                actor_id,
                True,
            )
        candidate.created_knowledge_id = knowledge_id
        if knowledge_id not in document.knowledge_ids:
            document.knowledge_ids = [*document.knowledge_ids, knowledge_id]
    else:
        start = payload.get("fromId") or _endpoint_id(graph, payload.get("from", ""))
        end = payload.get("toId") or _endpoint_id(graph, payload.get("to", ""))
        missing = [
            name
            for name, resolved in (
                (payload.get("from", ""), start),
                (payload.get("to", ""), end),
            )
            if not resolved
        ]
        if missing:
            raise AppError(
                409,
                "CANDIDATE_ENDPOINTS_MISSING",
                "请先确认两端知识点：" + "、".join(missing),
            )
        relation_id = str(uuid4())
        graph.save_relation(
            relation_id,
            RelationInput(
                from_id=start,
                to=end,
                type=payload["type"],
                explanation=payload.get("explanation", "")[:2000] or candidate.name,
                source_id=source_id,
                applicability="",
                status="PUBLISHED" if publish else "DRAFT",
            ),
            actor_id,
            True,
        )
        candidate.created_knowledge_id = relation_id
        if relation_id not in document.relation_ids:
            document.relation_ids = [*document.relation_ids, relation_id]

    candidate.status = "APPROVED"
    candidate.reviewed_at = utcnow()
    document.updated_at = utcnow()
    return candidate.created_knowledge_id


def reject(db, candidate: KnowledgeCandidate, *, reason: str) -> None:
    candidate.status = "REJECTED"
    candidate.reason = reason[:500] or "管理员未采纳"
    candidate.reviewed_at = utcnow()


def audit(db, actor_id: str, action: str, resource_id: str) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, resource_id=resource_id))
