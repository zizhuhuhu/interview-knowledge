"""Persist and activate versioned teaching-organization snapshots.

The snapshot stores the outline as data: no chapter becomes a Neo4j node, and a
rollback is a pointer change. Activation refuses a snapshot whose document text
changed after planning, so the directory and the text cannot drift apart.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select

from app.learning_outline import text_revision_hash
from app.models import Document, DocumentLearningOutline

SCHEMA_VERSION = "outline.v1"
POLICY_VERSION = "outline.v1"


def snapshot_payload(report: dict[str, Any]) -> dict[str, Any]:
    """Convert a planner report into the stored unit/membership contract."""

    units: list[dict[str, Any]] = []
    for unit in report["groups"] + report["subjects"] + report["sections"]:
        units.append(
            {
                "unitId": unit["id"],
                "parentUnitId": unit.get("parentId"),
                "kind": unit["kind"],
                "title": unit["title"],
                "order": unit["order"],
                "subjectKey": unit.get("subjectKey"),
                "subjectKnowledgeId": unit.get("knowledgeId"),
                "dimensionId": None,
                "sectionId": unit["id"] if unit["kind"] == "SECTION" else None,
                **(
                    {"sourceSegmentIndex": unit["sourceSegmentIndex"]}
                    if unit.get("sourceSegmentIndex") is not None
                    else {}
                ),
            }
        )
    memberships = [
        {
            "knowledgeId": item["knowledgeId"],
            "name": item["name"],
            "role": item["role"],
            "primaryUnitId": item["primaryUnitId"],
            "references": [],
            "reasonCodes": list(item["reasonCodes"]),
            "sourceEvidenceIds": [],
            "group": item["group"],
            "topic": item["topic"],
        }
        for item in report["memberships"]
    ]
    return {
        "schemaVersion": SCHEMA_VERSION,
        "documentId": report["document"]["id"],
        "units": units,
        "memberships": memberships,
    }


def validate(payload: dict[str, Any]) -> None:
    """One default home per member, and every home must exist."""

    unit_ids = [unit["unitId"] for unit in payload["units"]]
    if len(unit_ids) != len(set(unit_ids)):
        raise ValueError("组织快照存在重复的 unitId")
    known = set(unit_ids)
    homes: dict[str, list[str]] = {}
    for membership in payload["memberships"]:
        knowledge_id = membership["knowledgeId"]
        homes.setdefault(knowledge_id, []).append(membership["primaryUnitId"])
        if membership["primaryUnitId"] not in known:
            raise ValueError(f"{knowledge_id} 的归属单位不存在")
        if membership.get("name") is None:
            raise ValueError(f"{knowledge_id} 缺少名称")
    for knowledge_id, units in homes.items():
        if len(units) != 1:
            raise ValueError(f"{knowledge_id} 有 {len(units)} 个默认归属")
    for unit in payload["units"]:
        parent = unit.get("parentUnitId")
        if parent and parent not in known:
            raise ValueError(f"{unit['unitId']} 的父单位不存在")


def input_hash(
    text_hash: str, payload: dict[str, Any], policy_version: str = POLICY_VERSION
) -> str:
    """Stable identity of a snapshot: same text, units and roles produce one version."""

    canonical = {
        "schema": payload["schemaVersion"],
        "policy": policy_version,
        "text": text_hash,
        "units": sorted(
            (
                unit["unitId"],
                unit["kind"],
                unit["title"],
                unit.get("parentUnitId") or "",
            )
            for unit in payload["units"]
        ),
        "memberships": sorted(
            (
                item["knowledgeId"],
                item["role"],
                item["primaryUnitId"],
                tuple(sorted(item["reasonCodes"])),
            )
            for item in payload["memberships"]
        ),
    }
    return hashlib.sha256(
        json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def latest(session, document_id: str) -> DocumentLearningOutline | None:
    return session.scalars(
        select(DocumentLearningOutline)
        .where(DocumentLearningOutline.document_id == document_id)
        .order_by(DocumentLearningOutline.outline_version.desc())
    ).first()


def current(session, document: Document) -> DocumentLearningOutline | None:
    if not document.active_learning_outline_id:
        return None
    return session.get(DocumentLearningOutline, document.active_learning_outline_id)


def save(
    session,
    document: Document,
    report: dict[str, Any],
    policy_version: str = POLICY_VERSION,
) -> tuple[DocumentLearningOutline, bool]:
    """Write a new version, or reuse the identical one; returns (row, created)."""

    payload = snapshot_payload(report)
    validate(payload)
    text_hash = text_revision_hash(document.segments or [])
    digest = input_hash(text_hash, payload, policy_version)
    previous = latest(session, document.id)
    if previous is not None and previous.input_hash == digest:
        return previous, False
    version = 1 if previous is None else int(previous.outline_version) + 1
    outline = DocumentLearningOutline(
        document_id=document.id,
        outline_version=version,
        input_hash=digest,
        text_revision_hash=text_hash,
        policy_version=policy_version,
        payload=payload,
        quality_report={
            "counts": report["counts"],
            "missingCoreSubjects": report.get("missingCoreSubjects", []),
            "conflicts": report.get("conflicts", []),
        },
    )
    session.add(outline)
    session.flush()
    return outline, True


def activate(session, document: Document, outline: DocumentLearningOutline) -> None:
    """Point the document at a snapshot that still matches its stored text."""

    if outline.document_id != document.id:
        raise ValueError("组织快照不属于该文档")
    text_hash = text_revision_hash(document.segments or [])
    if outline.text_revision_hash != text_hash:
        raise ValueError("文档修订已变化，请重新规划后再激活")
    document.active_learning_outline_id = outline.id
    session.flush()
