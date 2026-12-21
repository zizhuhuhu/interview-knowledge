"""Validated model candidates are ingested into the public knowledge graph.

Concepts are written before relations. A relation is only created when both
endpoints resolve to existing graph nodes, preventing dangling graph edges.
"""

import re
from uuid import uuid4

from sqlalchemy import func, select

from app.errors import AppError
from app.graph import GraphRepository
from app.learning_store import enqueue_missing_learning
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


def _endpoint_id(db, graph: GraphRepository, document: Document, name: str) -> str:
    key = " ".join(name.split()).lower()
    if not key:
        return ""
    local = db.scalars(
        select(KnowledgeCandidate.created_knowledge_id)
        .where(
            KnowledgeCandidate.document_id == document.id,
            KnowledgeCandidate.kind == "CONCEPT",
            KnowledgeCandidate.status.in_(("APPROVED", "PENDING")),
            func.lower(KnowledgeCandidate.name) == key,
        )
        .distinct()
    ).all()
    if local:
        return local[0] if len(local) == 1 and local[0] else ""
    return graph.match_knowledge([key]).get(key, "")


def approve(
    db,
    graph: GraphRepository,
    document: Document,
    candidate: KnowledgeCandidate,
    *,
    publish: bool,
    actor_id: str,
    learning_schema: str | None = None,
) -> str:
    """Write one approved candidate and return the created graph id."""
    if candidate.created_knowledge_id:
        return candidate.created_knowledge_id
    source_id = ensure_document_source(graph, document, actor_id)
    payload = candidate.payload or {}

    if candidate.kind == "CONCEPT":
        key, existing = semantic_key(graph, candidate, document)
        if not payload.get("semanticKey"):
            existing = candidate.matched_id or existing
        if existing:
            # The model reused a semantic key: the node already exists, so link it
            # and keep this candidate's name resolvable for later relations.
            knowledge_id = existing
            if existing != candidate.matched_id:
                graph.add_alias(existing, candidate.name, actor_id)
            candidate.matched_id = existing
        else:
            candidate.matched_id = None
            knowledge_id = str(uuid4())
            graph.save_knowledge(
                knowledge_id,
                KnowledgeInput(
                    name=candidate.name,
                    semantic_key=key,
                    aliases=payload.get("aliases", "")[:500],
                    scope=(document.scope or "Java")[:100],
                    topic=payload.get("topic", "")[:100],
                    section_path=payload.get("sectionPath", "")[:1000],
                    topic_order=payload.get("topicOrder", 10000),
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
        if publish and learning_schema and (
            not candidate.matched_id
            or graph.get("Knowledge", knowledge_id).get("status") == "PUBLISHED"
        ):
            enqueue_missing_learning(db, document, knowledge_id, learning_schema)
    else:
        start = payload.get("fromId") or _endpoint_id(
            db, graph, document, payload.get("from", "")
        )
        end = payload.get("toId") or _endpoint_id(
            db, graph, document, payload.get("to", "")
        )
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


def auto_approve_pending(
    db,
    graph: GraphRepository,
    document: Document,
    *,
    actor_id: str,
    learning_schema: str | None = None,
) -> tuple[int, int]:
    """Publish every valid model candidate for a document without a review step.

    Concepts are processed before relations so relation endpoints can resolve to
    nodes created moments earlier. Duplicate edges reuse the existing graph edge.
    Invalid candidates are closed with an explicit reason rather than left in a
    review queue that the product no longer uses.
    """
    document_id = document.id
    candidate_ids = db.scalars(
        select(KnowledgeCandidate.id)
        .where(
            KnowledgeCandidate.document_id == document_id,
            KnowledgeCandidate.status == "PENDING",
        )
        .order_by(
            KnowledgeCandidate.kind,
            KnowledgeCandidate.importance.desc(),
            KnowledgeCandidate.created_at,
            KnowledgeCandidate.id,
        )
    ).all()
    approved, skipped = 0, 0

    for candidate_id in candidate_ids:
        candidate = db.scalar(
            select(KnowledgeCandidate)
            .where(KnowledgeCandidate.id == candidate_id)
            .with_for_update()
        )
        if candidate is None or candidate.status != "PENDING":
            continue
        document = db.get(Document, document_id)
        if document is None:
            raise AppError(404, "NOT_FOUND", "文档不存在")

        try:
            approve(
                db,
                graph,
                document,
                candidate,
                publish=True,
                actor_id=actor_id,
                learning_schema=learning_schema,
            )
            db.commit()
            approved += 1
        except AppError as error:
            db.rollback()
            candidate = db.scalar(
                select(KnowledgeCandidate)
                .where(KnowledgeCandidate.id == candidate_id)
                .with_for_update()
            )
            document = db.get(Document, document_id)
            if document is None:
                raise AppError(404, "NOT_FOUND", "文档不存在")
            if candidate is None or candidate.status != "PENDING":
                continue

            if error.code == "DUPLICATE_RELATION" and candidate.kind == "RELATION":
                ensure_document_source(graph, document, actor_id)
                payload = candidate.payload or {}
                start = payload.get("fromId") or _endpoint_id(
                    db, graph, document, payload.get("from", "")
                )
                end = payload.get("toId") or _endpoint_id(
                    db, graph, document, payload.get("to", "")
                )
                existing_id = graph.find_relation_id(
                    start, end, str(payload.get("type", ""))
                )
                if existing_id:
                    candidate.created_knowledge_id = existing_id
                    candidate.status = "APPROVED"
                    candidate.reason = "相同关系已存在，已自动复用现有关系"
                    if existing_id not in document.relation_ids:
                        document.relation_ids = [*document.relation_ids, existing_id]
                    approved += 1
                else:
                    candidate.status = "REJECTED"
                    candidate.reason = "重复关系已存在，未重复创建"
                    skipped += 1
            else:
                candidate.status = "REJECTED"
                candidate.reason = f"自动入库校验未通过：{error.message}"[:500]
                skipped += 1
            candidate.reviewed_at = utcnow()
            document.updated_at = utcnow()
            db.commit()

    if approved or skipped:
        audit(db, actor_id, "candidate.auto_ingest", document_id)
        db.commit()
    return approved, skipped


def reject(db, candidate: KnowledgeCandidate, *, reason: str) -> None:
    candidate.status = "REJECTED"
    candidate.reason = reason[:500] or "管理员未采纳"
    candidate.reviewed_at = utcnow()


def audit(db, actor_id: str, action: str, resource_id: str) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, resource_id=resource_id))
