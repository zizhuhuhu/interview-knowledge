"""P1 tests: durable jobs, atomic publication and read-only summaries."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from app.learning_schemas import LearningPayload
from app.learning_store import LeaseLost, claim, publish
from app.learning_worker import LearningWorker
from app.models import Document, LearningJob

FIXTURE = Path(__file__).parent / "fixtures" / "learning" / "arraylist.json"
KNOWLEDGE = "k-arraylist"
DOCUMENT = "doc-collection"


class FakeGraph:
    def __init__(self, nodes: dict | None = None):
        self.nodes = nodes or {}

    def get(self, label: str, resource_id: str) -> dict:
        if label != "Knowledge":
            return {}
        return self.nodes.get(resource_id, {})


class FakeGenerator:
    def __init__(self):
        self.calls = 0

    def generate(self, knowledge: dict, *, document_id, technology_version: str) -> LearningPayload:
        self.calls += 1
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        payload["knowledgeId"] = knowledge["id"]
        payload["technologyVersion"] = technology_version
        payload["evidence"] = [
            entry
            for entry in payload["evidence"]
            if entry["kind"] != "DOCUMENT"
            or entry["document"]["documentId"] == "9e624bc4-9a06-4cd7-93e4-08453d6c4864"
        ]
        return LearningPayload.model_validate(payload)


def seed(db, *, deleted: bool = False, knowledge_ids: tuple[str, ...] = (KNOWLEDGE,)) -> None:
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
                knowledge_ids=list(knowledge_ids),
                relation_ids=[],
                uploaded_by="test-admin",
                deleted_at=datetime(2026, 12, 1) if deleted else None,
            )
        )
        session.commit()


def wire(client, *, nodes: dict | None = None, generator=None):
    graph = FakeGraph(nodes or {KNOWLEDGE: {"id": KNOWLEDGE, "name": "ArrayList"}})
    client.app.state.graph = graph
    client.app.state.learning_generator = generator
    return graph


def job_count(db) -> int:
    with db.session_factory() as session:
        return len(session.query(LearningJob).all())


def test_job_pages_have_unique_order_for_equal_creation_times(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    ids = ("k-one", "k-two", "k-three")
    seed(db, knowledge_ids=ids)
    wire(client, nodes={key: {"id": key, "name": key} for key in ids}, generator=FakeGenerator())
    job_ids = []
    for key in ids:
        response = client.post(f"/api/v1/admin/knowledge/{key}/learning-jobs", json={"documentId": DOCUMENT})
        assert response.status_code == 202
        job_ids.append(response.json()["jobId"])
    with db.session_factory() as session:
        for job in session.query(LearningJob).all():
            job.created_at = datetime(2026, 12, 12)
        session.commit()
    pages = [client.get(f"/api/v1/admin/documents/{DOCUMENT}/learning-jobs?page={page}&pageSize=1").json() for page in (1, 2, 3)]
    assert [page["items"][0]["id"] for page in pages] == sorted(job_ids, reverse=True)


def test_get_summary_creates_profile_without_generating(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db)
    wire(client)

    response = client.get(f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning?documentId={DOCUMENT}")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "NOT_GENERATED"
    assert [dimension["id"] for dimension in body["dimensions"]] == [
        "basics",
        "mechanism",
        "practice",
        "comparison",
        "prerequisites",
        "advanced",
    ]
    assert all(dimension["total"] == 0 for dimension in body["dimensions"])
    assert job_count(db) == 0


def test_unknown_knowledge_and_context_mismatch_are_404(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db, knowledge_ids=("other-knowledge",))
    wire(client)

    missing = client.get("/api/v1/admin/knowledge/does-not-exist/learning")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "KNOWLEDGE_NOT_FOUND"

    mismatch = client.get(f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning?documentId={DOCUMENT}")
    assert mismatch.status_code == 404
    assert mismatch.json()["error"]["code"] == "CONTEXT_MISMATCH"


def test_soft_deleted_document_is_hidden(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db, deleted=True)
    wire(client)

    response = client.get(f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning?documentId={DOCUMENT}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"


def test_job_creation_requires_a_generator(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db)
    wire(client, generator=None)

    response = client.post(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs", json={"documentId": DOCUMENT}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MODEL_UNAVAILABLE"


def test_job_is_idempotent_and_publishes_atomically(api):
    client, db, settings = api
    from tests.conftest import login

    login(client)
    seed(db)
    generator = FakeGenerator()
    graph = wire(client, generator=generator)

    created = client.post(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs", json={"documentId": DOCUMENT}
    )
    assert created.status_code == 202, created.text
    job_id = created.json()["jobId"]
    assert created.json()["reused"] is False

    repeat = client.post(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs", json={"documentId": DOCUMENT}
    )
    assert repeat.status_code == 202
    assert repeat.json()["jobId"] == job_id
    assert repeat.json()["reused"] is True
    assert job_count(db) == 1

    worker = LearningWorker(db, settings, graph, generator)
    assert worker.process_once() is True
    assert generator.calls == 1

    job = client.get(f"/api/v1/admin/learning-jobs/{job_id}").json()
    assert job["status"] == "DONE"
    assert job["resultVersionId"]

    summary = client.get(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning?documentId={DOCUMENT}"
    ).json()
    assert summary["state"] == "READY"
    assert summary["freshness"] == "CURRENT"
    comparison = next(d for d in summary["dimensions"] if d["id"] == "comparison")
    assert comparison["total"] == 4
    assert comparison["items"][0]["comparison"]["peer"]["name"] == "LinkedList"


def test_item_detail_returns_claims_and_evidence(api):
    client, db, settings = api
    from tests.conftest import login

    login(client)
    seed(db)
    generator = FakeGenerator()
    graph = wire(client, generator=generator)
    client.post(f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs", json={"documentId": DOCUMENT})
    LearningWorker(db, settings, graph, generator).process_once()

    summary = client.get(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning?documentId={DOCUMENT}"
    ).json()
    profile_id, version_id = summary["profileId"], summary["versionId"]

    detail = client.get(
        f"/api/v1/admin/learning-profiles/{profile_id}/versions/{version_id}"
        "/items/arraylist-vs-linkedlist"
    )
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["dimensionId"] == "comparison"
    assert body["item"]["claims"]
    assert body["evidence"]

    missing = client.get(
        f"/api/v1/admin/learning-profiles/{profile_id}/versions/{version_id}/items/nope"
    )
    assert missing.status_code == 409


def test_manual_version_and_activation_keep_history(api):
    client, db, settings = api
    from tests.conftest import login

    login(client)
    seed(db)
    generator = FakeGenerator()
    graph = wire(client, generator=generator)
    client.post(f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs", json={"documentId": DOCUMENT})
    LearningWorker(db, settings, graph, generator).process_once()

    summary = client.get(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning?documentId={DOCUMENT}"
    ).json()
    profile_id, auto_version = summary["profileId"], summary["versionId"]

    patched = client.patch(
        f"/api/v1/admin/learning-profiles/{profile_id}",
        json={
            "baseVersionId": auto_version,
            "overrides": {"arraylist-vs-linkedlist": {"title": "ArrayList 与 LinkedList（已校对）"}},
        },
    )
    assert patched.status_code == 200, patched.text
    manual_version = patched.json()["versionId"]
    assert manual_version != auto_version

    stale = client.patch(
        f"/api/v1/admin/learning-profiles/{profile_id}",
        json={"baseVersionId": auto_version, "overrides": {"x": {"title": "y"}}},
    )
    assert stale.status_code == 409

    restored = client.post(
        f"/api/v1/admin/learning-profiles/{profile_id}/activations",
        json={"versionId": auto_version},
    )
    assert restored.status_code == 200
    again = client.get(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning?documentId={DOCUMENT}"
    ).json()
    assert again["versionId"] == auto_version


def test_document_batch_enqueues_and_lists(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db, knowledge_ids=(KNOWLEDGE, "k-second"))
    wire(client, generator=FakeGenerator(), nodes={KNOWLEDGE: {"id": KNOWLEDGE}, "k-second": {"id": "k-second"}})

    batch = client.post(
        f"/api/v1/admin/documents/{DOCUMENT}/learning-jobs", json={"limit": 10}
    )
    assert batch.status_code == 202, batch.text
    body = batch.json()
    assert body["queued"] == 2
    assert body["reused"] == 0

    listed = client.get(f"/api/v1/admin/documents/{DOCUMENT}/learning-jobs?pageSize=10")
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert {item["status"] for item in listed.json()["items"]} == {"QUEUED"}
    assert {item["knowledgeId"] for item in listed.json()["items"]} == {KNOWLEDGE, "k-second"}
    latest_url = f"/api/v1/admin/documents/{DOCUMENT}/learning-jobs/latest"
    latest = client.get(latest_url)
    assert latest.status_code == 200, latest.text
    assert {item["knowledgeId"] for item in latest.json()} == {KNOWLEDGE, "k-second"}
    original = next(item for item in latest.json() if item["knowledgeId"] == KNOWLEDGE)
    with db.session_factory.begin() as session:
        session.get(LearningJob, original["id"]).status = "FAILED"
    retried = client.post(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs", json={"documentId": DOCUMENT}
    )
    assert retried.status_code == 202, retried.text
    assert retried.json()["jobId"] != original["id"]
    latest = client.get(latest_url).json()
    assert len(latest) == 2
    assert next(item for item in latest if item["knowledgeId"] == KNOWLEDGE)["id"] == retried.json()["jobId"]
    assert {item["status"] for item in latest} == {"QUEUED"}


def test_document_batch_all_nodes_is_complete_and_repeat_is_idempotent(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    ids = tuple(f"k-{i}" for i in range(25))
    seed(db, knowledge_ids=ids)
    wire(client, generator=FakeGenerator(), nodes={kid: {"id": kid} for kid in ids})
    url = f"/api/v1/admin/documents/{DOCUMENT}/learning-jobs"
    first = client.post(url, json={"allNodes": True, "limit": 1})
    assert first.status_code == 202, first.text
    assert first.json()["queued"] == 25
    assert first.json()["skipped"] == 0
    repeat = client.post(url, json={"allNodes": True})
    assert repeat.json()["reused"] == 25
    assert set(repeat.json()["jobIds"]) == set(first.json()["jobIds"])


def test_lost_lease_cannot_publish(api):
    client, db, _ = api
    from tests.conftest import login

    login(client)
    seed(db)
    generator = FakeGenerator()
    wire(client, generator=generator)
    created = client.post(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs", json={"documentId": DOCUMENT}
    )
    job_id = created.json()["jobId"]

    with db.session_factory() as session:
        job = claim(session, "worker-a")
        session.commit()
        assert job is not None and job.id == job_id
        payload = generator.generate({"id": KNOWLEDGE}, document_id=DOCUMENT, technology_version="unspecified")
        with pytest.raises(LeaseLost):
            publish(session, job, payload, owner="worker-b")
        session.rollback()

    still = client.get(f"/api/v1/admin/learning-jobs/{job_id}").json()
    assert still["status"] == "RUNNING"


def test_read_learning_without_document_id_falls_back_to_ready_document_profile(api):
    client, db, settings = api
    from tests.conftest import login

    login(client)
    seed(db)
    generator = FakeGenerator()
    graph = wire(client, generator=generator)

    created = client.post(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs",
        json={"documentId": DOCUMENT},
    )
    assert created.status_code == 202
    assert LearningWorker(db, settings, graph, generator).process_once() is True

    # Reading without documentId (e.g. from the cross-document resume graph)
    # should reuse the ready document-scoped profile instead of returning NOT_GENERATED.
    response = client.get(f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "READY"
    assert body["documentId"] == DOCUMENT
    assert body["versionId"] is not None
    assert body["freshness"] == "CURRENT"
