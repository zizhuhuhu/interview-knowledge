"""v2 summary and dimension endpoints must serialize the new contract."""

import json
from pathlib import Path

from app.learning_store import context_key
from app.models import Document, LearningProfile, LearningVersion

FIXTURE = Path(__file__).parent / "fixtures" / "learning" / "arraylist_v2.json"
KNOWLEDGE = "0c34aec1-56b5-4e98-be31-76560d77b21d"
DOCUMENT = "doc-v2"
PROFILE = "p-v2"
VERSION = "v-v2"


class FakeGraph:
    def read(self, operation, *args):
        return [], []

    def get(self, label: str, resource_id: str) -> dict:
        if label != "Knowledge":
            return {}
        return {"id": resource_id, "name": "ArrayList"}


def seed(db) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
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
                knowledge_ids=[KNOWLEDGE],
                relation_ids=[],
                uploaded_by="test-admin",
            )
        )
        session.add(
            LearningProfile(
                id=PROFILE,
                knowledge_id=KNOWLEDGE,
                context_key=context_key(DOCUMENT),
                document_id=DOCUMENT,
                technology_version="unspecified",
                active_version_id=VERSION,
                state="READY",
                manual_overrides={},
            )
        )
        session.add(
            LearningVersion(
                id=VERSION,
                profile_id=PROFILE,
                input_hash="a" * 64,
                schema_version="learning.v2",
                payload=payload,
                quality_report={},
            )
        )
        session.commit()


def wire(client) -> None:
    client.app.state.graph = FakeGraph()


def test_summary_returns_the_v2_shape(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db)
    wire(client)
    response = client.get(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning?documentId={DOCUMENT}"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["schemaVersion"] == "learning.v2"
    assert body["state"] == "PARTIAL"
    assert body["outlineVersionId"] == "outline-arraylist-1"
    assert [dimension["id"] for dimension in body["dimensions"]] == [
        "basics",
        "mechanism",
        "practice",
        "comparison",
        "prerequisites",
        "advanced",
    ]
    mechanism = body["dimensions"][1]
    assert mechanism["presentation"] == "ARTICLE"
    assert mechanism["title"] == "ArrayList 的工作原理"
    assert mechanism["sections"] == 3
    assert "items" not in mechanism
    comparison = body["dimensions"][3]
    assert comparison["presentation"] == "COMPARISONS"
    assert [entry["peer"] for entry in comparison["entries"]] == [
        "LinkedList",
        "CopyOnWriteArrayList",
    ]


def test_dimension_endpoint_returns_article_and_comparison(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db)
    wire(client)
    base = f"/api/v1/admin/learning-profiles/{PROFILE}/versions/{VERSION}/dimensions"

    article = client.get(f"{base}/mechanism")
    assert article.status_code == 200, article.text
    body = article.json()
    assert body["presentation"] == "ARTICLE"
    assert body["dimensionId"] == "mechanism"
    assert body["article"]["title"] == "ArrayList 的工作原理"
    assert body["article"]["sections"][0]["objectiveKey"] == "arraylist.storage"
    assert {entry["id"] for entry in body["evidence"]} == {"e-doc", "e-ref"}
    assert body["items"] == []

    comparison = client.get(f"{base}/comparison")
    assert comparison.status_code == 200, comparison.text
    payload = comparison.json()
    assert payload["presentation"] == "COMPARISONS"
    assert [entry["peer"]["name"] for entry in payload["items"]] == [
        "LinkedList",
        "CopyOnWriteArrayList",
    ]
    assert payload["article"] is None


def test_dimension_endpoint_rejects_unknown_ids(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db)
    wire(client)
    response = client.get(
        f"/api/v1/admin/learning-profiles/{PROFILE}/versions/{VERSION}/dimensions/does-not-exist"
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DIMENSION_UNAVAILABLE"


def test_dimension_endpoint_requires_admin(api):
    client, db, _ = api
    seed(db)
    response = client.get(
        f"/api/v1/admin/learning-profiles/{PROFILE}/versions/{VERSION}/dimensions/mechanism"
    )
    assert response.status_code in (401, 403)


def test_document_update_skips_current_versions(api):
    client, db, _ = api
    from tests.conftest import login
    from app.learning_api import _context, _digest

    login(client)
    seed(db)
    wire(client)
    client.app.state.learning_generator = object()
    with db.session_factory() as session:
        document, revision = _context(session, client.app.state.graph, KNOWLEDGE, DOCUMENT)
        session.get(LearningVersion, VERSION).input_hash = _digest(KNOWLEDGE, document, revision, "unspecified")
        session.commit()
    result = client.post(f"/api/v1/admin/documents/{DOCUMENT}/learning-jobs", json={"allNodes": True})
    assert result.status_code == 202, result.text
    assert result.json()["queued"] == 0
    assert result.json()["skipped"] == 1
    assert result.json()["jobIds"] == []
