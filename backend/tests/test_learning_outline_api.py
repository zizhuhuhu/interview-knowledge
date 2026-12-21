"""The outline endpoint reads stored snapshots only; it never generates."""

from datetime import datetime

import pytest

from app import teaching_hierarchy
from app.models import Document, DocumentLearningOutline, KnowledgeCandidate

DOCUMENT = "doc-outline"
OUTLINE = "outline-1"


@pytest.fixture(autouse=True)
def graph_fixture(monkeypatch):
    monkeypatch.setattr(teaching_hierarchy, "_facts", lambda *_: ([], []))

PAYLOAD = {
    "schemaVersion": "outline.v1",
    "documentId": DOCUMENT,
    "units": [
        {
            "unitId": "group:map",
            "parentUnitId": None,
            "kind": "GROUP",
            "title": "Map",
            "order": 3,
            "subjectKey": None,
            "subjectKnowledgeId": None,
            "dimensionId": None,
            "sectionId": None,
        },
        {
            "unitId": "subject:java:java.util.hashmap",
            "parentUnitId": "group:map",
            "kind": "SUBJECT",
            "title": "HashMap",
            "order": 0,
            "subjectKey": "java:java.util.hashmap",
            "subjectKnowledgeId": "k-hashmap",
            "dimensionId": None,
            "sectionId": None,
        },
        {
            "unitId": "section:java:java.util.hashmap:put",
            "parentUnitId": "subject:java:java.util.hashmap",
            "kind": "SECTION",
            "title": "put 流程",
            "order": 1,
            "subjectKey": "java:java.util.hashmap",
            "subjectKnowledgeId": None,
            "dimensionId": None,
            "sectionId": "section:java:java.util.hashmap:put",
        },
        {
            "unitId": "group:other",
            "parentUnitId": None,
            "kind": "GROUP",
            "title": "其它知识",
            "order": 90,
            "subjectKey": None,
            "subjectKnowledgeId": None,
            "dimensionId": None,
            "sectionId": None,
        },
    ],
    "memberships": [
        {
            "knowledgeId": "k-hashmap",
            "name": "HashMap",
            "role": "CORE",
            "primaryUnitId": "subject:java:java.util.hashmap",
            "references": [],
            "reasonCodes": ["SUBJECT_CENTRE"],
            "sourceEvidenceIds": [],
            "group": "Map",
            "topic": "Map",
        },
        {
            "knowledgeId": "k-putval",
            "name": "putVal",
            "role": "DETAIL",
            "primaryUnitId": "subject:java:java.util.hashmap",
            "references": [],
            "reasonCodes": ["SEMANTIC_KEY_NAMESPACE"],
            "sourceEvidenceIds": [],
            "group": "Map",
            "topic": "Map",
        },
        {
            "knowledgeId": "k-tree-set",
            "name": "TreeSet",
            "role": "UNRESOLVED",
            "primaryUnitId": "group:other",
            "references": [],
            "reasonCodes": ["CONCEPT_WITHOUT_SECTION"],
            "sourceEvidenceIds": [],
            "group": "其它知识",
            "topic": "待归类",
        },
    ],
}


def seed(db, *, deleted: bool = False, outline: bool = True, active: bool = False):
    with db.session_factory() as session:
        session.add(
            Document(
                id=DOCUMENT,
                name="collection.md",
                original_name="collection.md",
                scope="java集合框架",
                object_key=f"objects/{DOCUMENT}",
                byte_size=1024,
                sha256="a" * 64,
                status="TEXT_READY",
                segment_count=498,
                knowledge_ids=["k-hashmap", "k-putval", "k-tree-set"],
                relation_ids=[],
                uploaded_by="test-admin",
                deleted_at=datetime(2026, 12, 1) if deleted else None,
                active_learning_outline_id=OUTLINE if active else None,
            )
        )
        if outline:
            session.add(
                DocumentLearningOutline(
                    id=OUTLINE,
                    document_id=DOCUMENT,
                    outline_version=2,
                    input_hash="i" * 64,
                    text_revision_hash="t" * 64,
                    policy_version="outline.v1",
                    payload=PAYLOAD,
                    quality_report={
                        "counts": {
                            "knowledge": 3,
                            "subjects": 1,
                            "sections": 1,
                            "roles": {"CORE": 1, "DETAIL": 1, "UNRESOLVED": 1},
                        },
                        "missingCoreSubjects": [],
                        "conflicts": [],
                    },
                    created_at=datetime(2026, 12, 8, 9, 0),
                )
            )
        session.commit()


def login():
    from tests.conftest import login as do_login

    return do_login


def test_derived_outline_keeps_nested_concepts_in_their_own_dimensions(api, monkeypatch):
    client, db, _ = api
    seed(db, outline=False)
    login()(client)
    nodes = [
        {"id": "optimistic", "semanticKey": "java:optimistic-lock", "name": "乐观锁", "topic": "锁"},
        {"id": "cas", "semanticKey": "java:cas", "name": "CAS", "topic": "锁"},
        {"id": "aba", "semanticKey": "java:aba-problem", "name": "ABA 问题", "topic": "锁"},
        {"id": "spin", "semanticKey": "java:cas-spin", "name": "CAS 自旋", "topic": "锁"},
        {"id": "lock", "semanticKey": "java:reentrantlock", "name": "ReentrantLock", "topic": "锁"},
        {"id": "condition", "semanticKey": "java:condition", "name": "Condition", "topic": "锁"},
    ]
    monkeypatch.setattr(teaching_hierarchy, "_facts", lambda *_: (nodes, []))
    response = client.get(f"/api/v1/admin/documents/{DOCUMENT}/learning-outline")
    assert response.status_code == 200, response.text
    outline = response.json()
    assert outline["active"]
    group, = outline["units"]
    roots = {node["subjectKnowledgeId"]: node for node in group["children"]}
    assert roots.keys() == {"optimistic", "lock"}
    cas, = roots["optimistic"]["children"]
    assert (cas["subjectKnowledgeId"], cas["dimensionId"]) == ("cas", "practice")
    assert {n["subjectKnowledgeId"]: n["dimensionId"] for n in cas["children"]} == {
        "aba": "advanced", "spin": "mechanism",
    }
    condition, = roots["lock"]["children"]
    assert (condition["subjectKnowledgeId"], condition["dimensionId"]) == ("condition", "practice")


def test_derived_source_placement_requires_approved_literal_part_of(api, monkeypatch):
    client, db, _ = api
    seed(db, outline=False)
    login()(client)
    nodes = [
        {"id": "a", "semanticKey": "test:a", "name": "索引页", "topic": "存储"},
        {"id": "b", "semanticKey": "test:b", "name": "索引结构", "topic": "存储"},
        {"id": "c", "semanticKey": "test:c", "name": "回表", "topic": "存储"},
    ]
    with db.session_factory.begin() as session:
        session.add_all([
            KnowledgeCandidate(document_id=DOCUMENT, kind="RELATION", name="索引页归属",
                origin="EXTRACT", status="APPROVED", created_knowledge_id="r1",
                evidence=[{"quote": "索引页是索引结构的一部分"}]),
            KnowledgeCandidate(document_id=DOCUMENT, kind="RELATION", name="回表推断",
                origin="EXPAND", status="APPROVED", created_knowledge_id="r2",
                evidence=[{"quote": "索引结构包含回表"}]),
        ])
    edges = [{"id": "r1", "child": "a", "parent": "b"}, {"id": "r2", "child": "c", "parent": "b"}]
    monkeypatch.setattr(teaching_hierarchy, "_facts", lambda *_: (nodes, edges))
    response = client.get(f"/api/v1/admin/documents/{DOCUMENT}/learning-outline")
    assert response.status_code == 200
    root, = response.json()["units"]
    topics = {unit["subjectKnowledgeId"]: unit for unit in root["children"]}
    assert topics.keys() == {"b", "c"}
    child, = topics["b"]["children"]
    assert child["subjectKnowledgeId"] == "a"
    assert child["placementReason"] == "SOURCE_PART_OF"


def test_outline_tree_is_read_from_the_snapshot(api):
    client, db, _ = api
    seed(db)
    login()(client)

    response = client.get(f"/api/v1/admin/documents/{DOCUMENT}/learning-outline")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["outlineVersion"] == 2
    assert body["policyVersion"] == "outline.v1"
    assert body["active"] is False
    assert [unit["title"] for unit in body["units"]] == ["Map", "其它知识"]

    map_group = body["units"][0]
    assert map_group["kind"] == "GROUP"
    subject = map_group["children"][0]
    assert subject["title"] == "HashMap"
    assert subject["subjectKnowledgeId"] == "k-hashmap"
    assert subject["members"] == 2
    section = subject["children"][0]
    assert section["kind"] == "SECTION"
    assert section["title"] == "put 流程"
    assert section["sectionId"] == section["unitId"]

    assert [item["name"] for item in body["unresolved"]] == ["TreeSet"]
    assert body["counts"]["roles"]["UNRESOLVED"] == 1


def test_active_pointer_is_reported(api):
    client, db, _ = api
    seed(db, active=True)
    login()(client)
    body = client.get(
        f"/api/v1/admin/documents/{DOCUMENT}/learning-outline"
    ).json()
    assert body["active"] is True


def test_soft_deleted_document_and_missing_document_are_404(api):
    client, db, _ = api
    seed(db, deleted=True)
    login()(client)
    response = client.get(f"/api/v1/admin/documents/{DOCUMENT}/learning-outline")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    response = client.get("/api/v1/admin/documents/does-not-exist/learning-outline")
    assert response.status_code == 404


def test_document_without_snapshot_or_published_nodes_is_404(api, monkeypatch):
    client, db, _ = api
    seed(db, outline=False)
    monkeypatch.setattr(client.app.state.graph, "read", lambda *_: ([], []))
    login()(client)
    response = client.get(f"/api/v1/admin/documents/{DOCUMENT}/learning-outline")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "OUTLINE_NOT_FOUND"


def test_outline_requires_an_admin_session(api):
    client, db, _ = api
    seed(db)
    response = client.get(f"/api/v1/admin/documents/{DOCUMENT}/learning-outline")
    assert response.status_code in (401, 403)
