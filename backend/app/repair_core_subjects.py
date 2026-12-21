"""Repair a document's missing core subject from verbatim source evidence.

Only a subject that already owns internal details in the document is eligible, and
only quotes that appear verbatim in stored segments become evidence. Planning is
read-only and never calls a model. ``apply`` reuses ``review.approve`` so identity
dedupe, source links, document membership and the audit trail stay in one place.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from sqlalchemy import select
from sqlalchemy.orm import defer

from app.config import PROJECT_DIR
from app.learning_outline import (
    heading_titles,
    name_pattern,
    plan as outline_plan,
    text_revision_hash,
)
from app.models import AdminUser, Document, KnowledgeCandidate

DEFAULT_OUTPUT_DIR = PROJECT_DIR / "outputs" / "learning-repair"
QUOTE_LIMIT = 600
DEFINITION_LIMIT = 3
SECTION_LIMIT = 6
# "X 是一个/表示/属于…" defines the subject; "X 是否…"/"X 是通过…" explains a property.
DEFINITION_CUE = re.compile(r"\s*(?:是一个|是一种|表示|属于|基于|指|即|称为|是(?!否|通过))")
QUESTION_NUMBER = re.compile(r"^\s*(?:\d+[.、．]|[①-⑳]|[a-zA-Z][.)])\s*")


def summary_from(quote: str) -> str:
    """First defining sentence, without the question numbering copied from the source."""

    text = QUESTION_NUMBER.sub("", quote.strip())
    head = text.split("。", 1)[0].strip()
    return f"{head}。" if head else ""


def definition_evidence(
    segments: list[dict], name: str, limit: int = DEFINITION_LIMIT
) -> list[dict[str, Any]]:
    """Sentences that define the subject (``HashMap 是…``), never incidental mentions."""

    pattern = name_pattern(name)
    found: list[dict[str, Any]] = []
    for segment in segments:
        text = segment.get("text", "")
        stripped = text.lstrip()
        # Headings, quotes, tables and images mention the subject without defining it.
        if stripped.startswith(("#", ">", "|", "![", "```", "~~~")):
            continue
        match = pattern.search(text)
        if match is None:
            continue
        tail = text[match.end() : match.end() + 4]
        if DEFINITION_CUE.match(tail) is None:
            continue
        found.append(
            {
                "quote": text.strip()[:QUOTE_LIMIT],
                "locator": segment.get("locator", ""),
                "segmentIndex": segment.get("index"),
            }
        )
        if len(found) >= limit:
            break
    return found


def section_evidence(
    segments: list[dict], name: str, limit: int = SECTION_LIMIT
) -> list[dict[str, Any]]:
    """Headings the document devotes to the subject: its internal chapters."""

    locators = {segment.get("index"): segment.get("locator", "") for segment in segments}
    found = []
    for heading in heading_titles(segments, name)[:limit]:
        found.append(
            {
                "quote": heading["line"],
                "locator": locators.get(heading["segmentIndex"], ""),
                "segmentIndex": heading["segmentIndex"],
            }
        )
    return found


def validate_evidence(segments: list[dict], evidence: list[dict]) -> list[str]:
    """Every quote must appear verbatim in the segment it claims."""

    by_index = {segment.get("index"): segment.get("text", "") for segment in segments}
    errors: list[str] = []
    for entry in evidence:
        text = by_index.get(entry.get("segmentIndex"))
        if text is None:
            errors.append("EVIDENCE_SEGMENT_MISSING")
            continue
        if not entry.get("quote") or entry["quote"] not in text:
            errors.append("EVIDENCE_NOT_VERBATIM")
    return sorted(set(errors))


def decide(
    subject_key: str,
    existing_knowledge_ids: list[str],
    document_knowledge_ids: set[str],
    approved_candidates: list[str],
) -> tuple[str, str]:
    """CREATE, LINK or SKIP; ambiguous duplicates are never created twice."""

    member = [identifier for identifier in existing_knowledge_ids if identifier in document_knowledge_ids]
    if member:
        return "SKIP", "ALREADY_MEMBER"
    if existing_knowledge_ids:
        return "LINK", "EXISTING_NODE_OUTSIDE_DOCUMENT"
    if approved_candidates:
        return "SKIP", "APPROVED_CANDIDATE_EXISTS"
    return "CREATE", "MISSING_CORE_SUBJECT"


def build_payload(
    subject_key: str,
    name: str,
    group: str,
    sections: list[dict],
    definition: list[dict],
    revision_hash: str,
    run_id: str,
) -> dict[str, Any]:
    summary = summary_from(definition[0]["quote"]) if definition else ""
    return {
        "semanticKey": subject_key,
        "topic": group[:100],
        "sectionPath": f"{group} / {name}"[:1000],
        "topicOrder": 10000,
        "summary": summary[:500],
        "aliases": name[:500],
        "repairRunId": run_id,
        "textRevisionHash": revision_hash,
        "sections": [entry["quote"] for entry in sections],
    }


def plan(
    document: Document,
    nodes: list[dict],
    candidates: list[KnowledgeCandidate],
    *,
    subjects: Iterable[str] = (),
    lookup_existing: Callable[[str], list[str]] | None = None,
    outline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Plan one repair per missing core subject; nothing is written here."""

    outline = outline or outline_plan(document, nodes, candidates)
    segments = list(document.segments or [])
    revision_hash = text_revision_hash(segments)
    run_id = uuid.uuid4().hex
    members = set(document.knowledge_ids or [])
    wanted = {key.strip().casefold() for key in subjects if key.strip()}
    groups = {unit["id"]: unit["title"] for unit in outline["groups"]}

    planned: list[dict[str, Any]] = []
    for entry in outline["missingCoreSubjects"]:
        subject_key = entry["subjectKey"]
        if wanted and subject_key.casefold() not in wanted:
            continue
        name = entry["displayName"]
        evidence_name = entry.get("evidenceName") or name
        section_titles = entry.get("sectionTitles") or []
        definition = definition_evidence(segments, evidence_name)
        sections = section_evidence(segments, evidence_name)
        evidence = definition + sections
        errors = validate_evidence(segments, evidence)
        if not definition:
            errors.append("MISSING_DEFINITION_EVIDENCE")
        existing = (
            list(lookup_existing(subject_key)) if lookup_existing else []
        )
        approved = [
            candidate.id
            for candidate in candidates
            if candidate.status == "APPROVED"
            and str((candidate.payload or {}).get("semanticKey", "")).casefold()
            == subject_key.casefold()
            and candidate.created_knowledge_id in existing
        ]
        action, reason = decide(subject_key, existing, members, approved)
        if action == "CREATE" and errors:
            action, reason = "BLOCK", "EVIDENCE_INVALID"
        group = _group_for(outline, subject_key, groups) or "Map"
        planned.append(
            {
                "subjectKey": subject_key,
                "displayName": name,
                "action": action,
                "reasonCode": reason,
                "group": group,
                "sectionTitles": section_titles,
                "existingKnowledgeIds": existing,
                "candidate": {
                    "kind": "CONCEPT",
                    "name": name,
                    "origin": "EXTRACT",
                    "status": "PENDING",
                    "importance": 0.95,
                    "payload": build_payload(
                        subject_key, name, group, sections, definition, revision_hash, run_id
                    ),
                    "evidence": evidence,
                },
                "validation": {"errors": errors, "quoteCount": len(evidence)},
            }
        )

    counts: dict[str, int] = {}
    for item in planned:
        counts[item["action"]] = counts.get(item["action"], 0) + 1
    return {
        "generatedAt": datetime.now(UTC).isoformat(),
        "runId": run_id,
        "textRevisionHash": revision_hash,
        "dryRun": True,
        "document": {
            "id": document.id,
            "name": document.name,
            "scope": document.scope,
            "knowledge": len(document.knowledge_ids or []),
            "segments": document.segment_count,
        },
        "outlineCounts": outline["counts"],
        "counts": counts,
        "repairs": planned,
    }


def _group_for(outline: dict[str, Any], subject_key: str, groups: dict[str, str]) -> str:
    for unit in outline["subjects"]:
        if unit.get("subjectKey") == subject_key:
            return groups.get(unit.get("parentId") or "", "")
    return ""


def apply(
    db,
    graph,
    document: Document,
    report: dict[str, Any],
    actor_id: str,
) -> dict[str, Any]:
    """Create and approve the planned candidates through the review service."""

    from app import review

    results: list[dict[str, str]] = []
    for repair in report["repairs"]:
        if repair["action"] not in ("CREATE", "LINK"):
            results.append(
                {
                    "subjectKey": repair["subjectKey"],
                    "status": "SKIPPED",
                    "detail": repair["reasonCode"],
                }
            )
            continue
        try:
            payload = repair["candidate"]
            candidate = KnowledgeCandidate(
                document_id=document.id,
                kind=payload["kind"],
                name=payload["name"],
                origin=payload["origin"],
                importance=payload["importance"],
                payload=dict(payload["payload"]),
                evidence=list(payload["evidence"]),
                status="PENDING",
            )
            if repair["action"] == "LINK":
                candidate.matched_id = repair["existingKnowledgeIds"][0]
            db.add(candidate)
            db.flush()
            knowledge_id = review.approve(
                db, graph, document, candidate, publish=True, actor_id=actor_id
            )
            db.commit()
            results.append(
                {
                    "subjectKey": repair["subjectKey"],
                    "status": "REPAIRED",
                    "knowledgeId": knowledge_id,
                    "candidateId": candidate.id,
                }
            )
        except Exception as error:  # noqa: BLE001 - one failed repair must not stop the rest
            db.rollback()
            results.append(
                {
                    "subjectKey": repair["subjectKey"],
                    "status": "FAILED",
                    "detail": f"{type(error).__name__}: {error}",
                }
            )
    return {"runId": report["runId"], "results": results}


def write(report: dict[str, Any], output: Path | None = None) -> Path:
    target = output or DEFAULT_OUTPUT_DIR / f"{report['document']['id']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return target


def run(document_id: str, subjects: Iterable[str] = (), apply_writes: bool = False, output: str = "") -> int:
    from app.config import get_settings
    from app.db.mysql import MySQLDatabase
    from app.db.neo4j import Neo4jDatabase
    from app.graph import GraphRepository

    settings = get_settings()
    mysql = MySQLDatabase(settings)
    neo4j = Neo4jDatabase(settings)
    graph = GraphRepository(neo4j)

    def lookup_existing(subject_key: str) -> list[str]:
        with neo4j.driver.session(database=neo4j.database) as session:
            return [
                record["id"]
                for record in session.run(
                    "MATCH (n:Knowledge) WHERE n.semanticKey = $key RETURN n.id AS id",
                    key=subject_key,
                )
            ]

    try:
        with mysql.session_factory() as session:
            document = session.scalars(
                select(Document).options(defer(Document.segments)).where(Document.id == document_id)
            ).first()
            if document is None or document.deleted_at is not None:
                raise SystemExit(f"文档不存在或已删除: {document_id}")
            nodes = _load_nodes(neo4j, list(document.knowledge_ids or []))
            candidates = list(
                session.scalars(
                    select(KnowledgeCandidate).where(
                        KnowledgeCandidate.document_id == document.id,
                        KnowledgeCandidate.kind == "CONCEPT",
                    )
                ).all()
            )
            report = plan(
                document,
                nodes,
                candidates,
                subjects=subjects,
                lookup_existing=lookup_existing,
            )
            path = write(report, Path(output) if output else None)
            print(f"文档 {report['document']['name']} · 修订 {report['textRevisionHash'][:12]}")
            for repair in report["repairs"]:
                print(
                    f"  {repair['action']:<6} {repair['displayName']} · {repair['reasonCode']}"
                    f" · 证据 {repair['validation']['quoteCount']}"
                    f" · 章节 {len(repair['sectionTitles'])}"
                    + (
                        f" · 校验 {','.join(repair['validation']['errors'])}"
                        if repair["validation"]["errors"]
                        else ""
                    )
                )
            if not report["repairs"]:
                print("  没有需要修复的缺失主体。")
            if apply_writes:
                actor = session.scalars(select(AdminUser).where(AdminUser.role == "admin")).first()
                if actor is None:
                    print("  没有管理员账号，不能写入审计。")
                    return 2
                result = apply(session, graph, document, report, actor.id)
                for item in result["results"]:
                    print(f"  {item['status']:<8} {item['subjectKey']} {item.get('detail', '')}".rstrip())
                report["apply"] = result
                write(report, path)
            print(f"  报告 {path}")
        return 0
    finally:
        neo4j.close()
        mysql.close()


def _load_nodes(graph, knowledge_ids: list[str]) -> list[dict]:
    if not knowledge_ids:
        return []
    with graph.driver.session(database=graph.database) as session:
        return [
            dict(record)
            for record in session.run(
                "MATCH (n:Knowledge) WHERE n.id IN $ids "
                "RETURN n.id AS id, n.name AS name, n.semanticKey AS semanticKey, "
                "n.topic AS topic ORDER BY n.name",
                ids=knowledge_ids,
            )
        ]
