"""Outline snapshots must be versioned data with one home per member."""

import copy
from types import SimpleNamespace

import pytest

from app.learning_outline import text_revision_hash
from app.learning_outline_store import (
    activate,
    input_hash,
    snapshot_payload,
    validate,
)

SEGMENTS = [
    {"index": 0, "text": "## Map\n\nHashMap 是一个基于哈希表的键值对集合。"},
]

UNIT = {
    "id": "group:map",
    "parentId": None,
    "kind": "GROUP",
    "title": "Map",
    "order": 3,
    "subjectKey": None,
    "knowledgeId": None,
}
SUBJECT = {
    "id": "subject:java:java.util.hashmap",
    "parentId": "group:map",
    "kind": "SUBJECT",
    "title": "HashMap",
    "order": 0,
    "subjectKey": "java:java.util.hashmap",
    "knowledgeId": "k-hashmap",
}
SECTION = {
    "id": "section:java:java.util.hashmap:put",
    "parentId": "subject:java:java.util.hashmap",
    "kind": "SECTION",
    "title": "put 流程",
    "order": 1,
    "subjectKey": "java:java.util.hashmap",
    "knowledgeId": None,
}


def membership(knowledge_id, unit_id, role="CORE"):
    return {
        "knowledgeId": knowledge_id,
        "name": knowledge_id,
        "role": role,
        "primaryUnitId": unit_id,
        "reasonCodes": ["SUBJECT_CENTRE"],
        "group": "Map",
        "topic": "Map",
    }


def report():
    return {
        "document": {
            "id": "doc-1",
            "name": "collection.md",
            "scope": "java集合框架",
            "knowledge": 2,
            "segments": len(SEGMENTS),
        },
        "groups": [dict(UNIT)],
        "subjects": [dict(SUBJECT), dict(SUBJECT, id="subject:java:java.util.list", title="List", knowledgeId="k-list")],
        "sections": [dict(SECTION)],
        "memberships": [
            membership("k-hashmap", "subject:java:java.util.hashmap"),
            membership("k-list", "subject:java:java.util.list"),
        ],
        "counts": {"knowledge": 2, "subjects": 2, "sections": 1, "roles": {"CORE": 2}},
        "missingCoreSubjects": [],
        "conflicts": [],
    }


def document(segments=None):
    return SimpleNamespace(
        id="doc-1",
        segments=list(SEGMENTS if segments is None else segments),
        active_learning_outline_id=None,
    )


def test_snapshot_keeps_units_as_data_and_links_members_once():
    payload = snapshot_payload(report())
    validate(payload)
    assert payload["schemaVersion"] == "outline.v1"
    assert payload["documentId"] == "doc-1"
    units = {unit["unitId"]: unit for unit in payload["units"]}
    assert units["subject:java:java.util.hashmap"]["parentUnitId"] == "group:map"
    assert units["subject:java:java.util.hashmap"]["subjectKnowledgeId"] == "k-hashmap"
    assert units["section:java:java.util.hashmap:put"]["sectionId"] == SECTION["id"]
    assert units["group:map"]["sectionId"] is None
    assert units["group:map"]["dimensionId"] is None
    assert {item["knowledgeId"] for item in payload["memberships"]} == {"k-hashmap", "k-list"}
    assert all(item["references"] == [] for item in payload["memberships"])


def test_validate_rejects_duplicate_units_and_missing_homes():
    payload = snapshot_payload(report())
    duplicated = copy.deepcopy(payload)
    duplicated["units"].append(dict(duplicated["units"][0]))
    with pytest.raises(ValueError):
        validate(duplicated)

    orphan = copy.deepcopy(payload)
    orphan["memberships"][0]["primaryUnitId"] = "subject:missing"
    with pytest.raises(ValueError):
        validate(orphan)

    two_homes = copy.deepcopy(payload)
    two_homes["memberships"].append(
        dict(two_homes["memberships"][0], primaryUnitId="subject:java:java.util.list")
    )
    with pytest.raises(ValueError):
        validate(two_homes)


def test_input_hash_ignores_noise_and_tracks_real_changes():
    payload = snapshot_payload(report())
    text_hash = text_revision_hash(SEGMENTS)
    baseline = input_hash(text_hash, payload)
    assert baseline == input_hash(text_hash, snapshot_payload(report()))

    renamed = copy.deepcopy(payload)
    renamed["units"][1]["title"] = "HashMap 基础"
    assert input_hash(text_hash, renamed) != baseline
    assert input_hash("other-revision", payload) != baseline


def test_activation_requires_the_same_document_and_text_revision():
    session = SimpleNamespace(flushed=0, flush=lambda: setattr(session, "flushed", session.flushed + 1))
    doc = document()
    revision = text_revision_hash(SEGMENTS)

    stale = SimpleNamespace(id="outline-1", document_id="doc-1", text_revision_hash="stale")
    with pytest.raises(ValueError):
        activate(session, doc, stale)
    assert doc.active_learning_outline_id is None

    foreign = SimpleNamespace(id="outline-2", document_id="doc-2", text_revision_hash=revision)
    with pytest.raises(ValueError):
        activate(session, doc, foreign)

    current = SimpleNamespace(id="outline-3", document_id="doc-1", text_revision_hash=revision)
    activate(session, doc, current)
    assert doc.active_learning_outline_id == "outline-3"
    assert session.flushed == 1
