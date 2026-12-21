"""Read-only member view of administrator-published knowledge and owned resumes.

This router deliberately has its own /api/v1/user/space paths. It reuses the
existing graph projection helpers, but never exposes the administrator router.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select

from app.dependencies import Db
from app.document_covers import cover_response
from app.documents import busy_learning_document_ids, is_space_ready_document
from app.errors import AppError
from app.graph import GraphRepository, public_data
from app.highlights import knowledge_highlights
from app.knowledge_structure import knowledge_paths
from app.members import current_member
from app.models import Document, Member, ResumeAnalysis, UserDocument
from app.relation_origins import relation_origins
from app.resume_matching import sync_resume_analysis_if_stale
from app.schemas import KnowledgeView, RelationView, Schema

router = APIRouter(prefix="/api/v1/user/space", tags=["用户知识空间"])
CurrentMember = Annotated[Member, Depends(current_member)]


def graph(request: Request) -> GraphRepository:
    return request.app.state.graph


Graph = Annotated[GraphRepository, Depends(graph)]


class SpaceDocument(Schema):
    id: str
    name: str
    scope: str
    status: str
    stage: str
    progress: int
    knowledge_count: int
    has_cover: bool = False
    relation_count: int
    created_at: str


class SpaceResume(Schema):
    id: str
    name: str
    byte_size: int
    status: str
    parse_status: str = "NOT_PARSED"
    parse_stage: str = ""
    parse_progress: int = 0
    matched_knowledge_count: int = 0
    extracted_skill_count: int = 0
    created_at: str


class SpaceView(Schema):
    documents: list[SpaceDocument]
    resumes: list[SpaceResume]


class GraphDocument(Schema):
    id: str
    name: str
    scope: str
    status: str
    knowledge_count: int


class MemberGraph(Schema):
    source_kind: str
    source_id: str
    title: str
    status: str
    parse_stage: str = ""
    parse_progress: int = 0
    parse_error: str | None = None
    analysis_summary: dict | None = None
    document: GraphDocument | None = None
    knowledge: list[KnowledgeView]
    relations: list[RelationView]
    # Resume graphs only: nodes the resume directly hit vs. 1-hop public context nodes.
    matched_ids: list[str] = []
    context_ids: list[str] = []


# Each resume-matched node brings at most this many 1-hop public neighbours as
# context, so isolated hits (e.g. a single "Java" node) still sit inside a
# readable local knowledge graph without flooding the canvas.
RESUME_CONTEXT_PER_NODE = 3
RESUME_CONTEXT_LIMIT = 60


def resume_context_ids(
    matched: set[str], relations: list[dict]
) -> list[str]:
    """Pick 1-hop neighbours of matched nodes, preferring bridges between hits."""
    anchors: dict[str, set[str]] = {}
    for row in relations:
        a, b = row.get("from"), row.get("to")
        if not a or not b or a == b:
            continue
        if a in matched and b not in matched:
            anchors.setdefault(b, set()).add(a)
        elif b in matched and a not in matched:
            anchors.setdefault(a, set()).add(b)
    quota: dict[str, int] = {}
    picked: list[str] = []
    for candidate, linked in sorted(
        anchors.items(), key=lambda item: (-len(item[1]), item[0])
    ):
        if len(picked) >= RESUME_CONTEXT_LIMIT:
            break
        if len(linked) < 2 and all(
            quota.get(anchor, 0) >= RESUME_CONTEXT_PER_NODE for anchor in linked
        ):
            continue
        picked.append(candidate)
        for anchor in linked:
            quota[anchor] = quota.get(anchor, 0) + 1
    return picked


def public_document(db, identifier: str) -> Document:
    row = db.scalar(
        select(Document).where(
            Document.id == identifier,
            Document.deleted_at.is_(None),
            Document.uploaded_by.is_not(None),
        )
    )
    if row is None:
        raise AppError(404, "DOCUMENT_NOT_FOUND", "知识文档不存在")
    return row


@router.get("")
def list_member_space(db: Db, user: CurrentMember) -> SpaceView:
    all_documents = db.scalars(
        select(Document)
        .where(Document.deleted_at.is_(None), Document.uploaded_by.is_not(None))
        .order_by(Document.created_at.desc(), Document.id)
    ).all()
    busy_doc_ids = busy_learning_document_ids(db, [row.id for row in all_documents])
    documents = [
        row for row in all_documents if is_space_ready_document(row, busy_doc_ids)
    ]
    resumes = db.scalars(
        select(UserDocument)
        .where(UserDocument.user_id == user.id, UserDocument.deleted_at.is_(None))
        .order_by(UserDocument.created_at.desc(), UserDocument.id)
    ).all()
    resume_ids = [row.id for row in resumes]
    analyses = (
        {
            item.resume_id: item
            for item in db.scalars(
                select(ResumeAnalysis).where(
                    ResumeAnalysis.resume_id.in_(resume_ids),
                    ResumeAnalysis.user_id == user.id,
                )
            ).all()
        }
        if resume_ids
        else {}
    )
    return SpaceView(
        documents=[
            SpaceDocument(
                id=row.id,
                name=row.name,
                scope=row.scope,
                status=row.status,
                stage=row.stage,
                progress=row.progress,
                knowledge_count=len(row.knowledge_ids or []),
                has_cover=bool(row.cover_key),
                relation_count=len(row.relation_ids or []),
                created_at=row.created_at.isoformat() + "Z",
            )
            for row in documents
        ],
        resumes=[
            SpaceResume(
                id=row.id,
                name=row.original_name,
                byte_size=row.byte_size,
                status=row.status,
                parse_status=row.parse_status or "NOT_PARSED",
                parse_stage=row.parse_stage or "",
                parse_progress=row.parse_progress or 0,
                matched_knowledge_count=len(
                    (analyses[row.id].matched_knowledge_ids or [])
                    if row.id in analyses
                    else []
                ),
                extracted_skill_count=len(
                    (analyses[row.id].extracted_skills or [])
                    if row.id in analyses
                    else []
                ),
                created_at=row.created_at.isoformat() + "Z",
            )
            for row in resumes
        ],
    )


@router.get("/documents/{document_id}/cover")
def member_document_cover(
    document_id: str, request: Request, db: Db, user: CurrentMember
) -> Response:
    return cover_response(request.app.state.settings, public_document(db, document_id))


@router.get("/documents/{document_id}/graph")
def document_graph(
    document_id: str, db: Db, repo: Graph, user: CurrentMember
) -> MemberGraph:
    document = public_document(db, document_id)
    ids = list(dict.fromkeys(document.knowledge_ids or []))
    rows, _ = repo.list_nodes(
        "Knowledge", 1, max(1, len(ids)), status="PUBLISHED", ids=ids
    )
    node_ids = {row["id"] for row in rows}
    highlights = knowledge_highlights(db, rows, document.id)
    paths = knowledge_paths(db, rows, document.id)
    knowledge = [
        public_data(
            {
                **row,
                "sourceHighlights": highlights.get(row["id"], []),
                "documentPaths": paths.get(row["id"], []),
            },
            KnowledgeView,
        )
        for row in rows
    ]

    relation_ids = set(document.relation_ids or [])
    all_relations, _ = repo.list_relations(1, 10000)
    selected = [
        row
        for row in all_relations
        if row.get("id") in relation_ids
        and row.get("status") == "PUBLISHED"
        and row.get("from") in node_ids
        and row.get("to") in node_ids
    ]
    origins = relation_origins(db, selected)
    relations = [
        public_data({**row, "sourceOrigins": origins.get(row["id"], [])}, RelationView)
        for row in selected
    ]
    return MemberGraph(
        source_kind="DOCUMENT",
        source_id=document.id,
        title=document.name,
        status=document.status,
        document=GraphDocument(
            id=document.id,
            name=document.name,
            scope=document.scope,
            status=document.status,
            knowledge_count=len(knowledge),
        ),
        knowledge=knowledge,
        relations=relations,
    )


@router.get("/resumes/{resume_id}/graph")
def resume_graph(
    resume_id: str, db: Db, repo: Graph, user: CurrentMember
) -> MemberGraph:
    resume = db.scalar(
        select(UserDocument).where(
            UserDocument.id == resume_id,
            UserDocument.user_id == user.id,
            UserDocument.deleted_at.is_(None),
        )
    )
    if resume is None:
        raise AppError(404, "RESUME_NOT_FOUND", "简历不存在")

    analysis = db.scalar(
        select(ResumeAnalysis).where(
            ResumeAnalysis.resume_id == resume.id,
            ResumeAnalysis.user_id == user.id,
        )
    )
    parse_status = resume.parse_status or "NOT_PARSED"
    if parse_status != "PARSED" or analysis is None:
        return MemberGraph(
            source_kind="RESUME",
            source_id=resume.id,
            title=resume.original_name,
            status=parse_status if parse_status != "PARSED" else "NOT_PARSED",
            parse_stage=resume.parse_stage or "",
            parse_progress=resume.parse_progress or 0,
            parse_error=resume.parse_error,
            knowledge=[],
            relations=[],
        )

    sync_resume_analysis_if_stale(db, repo, analysis)

    matched_ids = list(dict.fromkeys(analysis.matched_knowledge_ids or []))
    rows: list[dict] = []
    if matched_ids:
        rows, _ = repo.list_nodes(
            "Knowledge", 1, max(1, len(matched_ids)), status="PUBLISHED", ids=matched_ids
        )
    matched_set = {row["id"] for row in rows}
    relations: list[RelationView] = []
    context_rows: list[dict] = []
    selected: list[dict] = []
    if matched_set:
        all_relations, _ = repo.list_relations(1, 10000)
        published = [row for row in all_relations if row.get("status") == "PUBLISHED"]
        candidate_ids = resume_context_ids(matched_set, published)
        if candidate_ids:
            context_rows, _ = repo.list_nodes(
                "Knowledge", 1, len(candidate_ids), status="PUBLISHED", ids=candidate_ids
            )
        node_ids = matched_set | {row["id"] for row in context_rows}
        selected = [
            row
            for row in published
            if row.get("from") in node_ids
            and row.get("to") in node_ids
            # Context nodes only appear through their links to resume hits.
            and (row.get("from") in matched_set or row.get("to") in matched_set)
        ]
    knowledge = [public_data(row, KnowledgeView) for row in rows + context_rows]
    if selected:
        origins = relation_origins(db, selected)
        relations = [
            public_data({**row, "sourceOrigins": origins.get(row["id"], [])}, RelationView)
            for row in selected
        ]

    redaction = analysis.redaction_summary or {}
    return MemberGraph(
        source_kind="RESUME",
        source_id=resume.id,
        title=resume.original_name,
        status="PARSED",
        parse_stage=resume.parse_stage or "解析完成",
        parse_progress=100,
        analysis_summary={
            "version": analysis.version,
            "extractionMode": analysis.extraction_mode,
            "modelName": analysis.model_name,
            "totalSkills": len(analysis.extracted_skills or []),
            "matchedCount": len(rows),
            "contextCount": len(context_rows),
            "unmatchedCount": len(analysis.unmatched_skills or []),
            "redactedCount": int(redaction.get("total", 0)),
        },
        knowledge=knowledge,
        relations=relations,
        matched_ids=[row["id"] for row in rows],
        context_ids=[row["id"] for row in context_rows],
    )
