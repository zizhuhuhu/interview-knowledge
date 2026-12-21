"""Review flow: candidates reach Neo4j only through explicit approval."""

from conftest import login
from neo4j.exceptions import Neo4jError
from sqlalchemy import select

from app.learning_store import compute_input_hash
from app.models import Document, KnowledgeCandidate, LearningJob, LearningProfile

SEGMENTS = [
    {"index": 1, "locator": "第 1 行", "text": "HashMap 基于哈希表实现。"},
    {
        "index": 2,
        "locator": "第 5 行",
        "text": "ConcurrentHashMap 通过分段锁提升并发性能。",
    },
]


class FakeGraph:
    """Stands in for Neo4j so review logic is tested without a live database."""

    def __init__(self):
        self.sources = {}
        self.knowledge = {}
        self.relations = {}
        self.fail_relations = False

    def match_knowledge(self, names):
        found = {}
        for identifier, payload in self.knowledge.items():
            keys = {payload.name.lower(), payload.semantic_key.lower()}
            keys |= {alias.strip().lower() for alias in payload.aliases.split(",")}
            for key in keys:
                if key in names:
                    found.setdefault(key, identifier)
        return found

    def find_source_by_locator(self, locator):
        for identifier, payload in self.sources.items():
            if payload.locator == locator:
                return identifier
        return None

    def get(self, label, resource_id):
        payload = self.knowledge.get(resource_id) if label == "Knowledge" else None
        return {"id": resource_id, **payload.model_dump(by_alias=True)} if payload else {}

    def save_source(self, resource_id, payload, actor, create):
        self.sources[resource_id] = payload
        return payload

    def save_knowledge(self, resource_id, payload, actor, create):
        for identifier, existing in self.knowledge.items():
            if (
                identifier != resource_id
                and existing.semantic_key == payload.semantic_key
            ):
                raise Neo4jError("ConstraintValidationFailed")
        self.knowledge[resource_id] = payload
        return payload

    def add_alias(self, resource_id, alias, actor):
        payload = self.knowledge[resource_id]
        aliases = [item for item in payload.aliases.split(",") if item]
        if alias not in aliases:
            aliases.append(alias)
            self.knowledge[resource_id] = payload.model_copy(
                update={"aliases": ",".join(aliases)}
            )

    def save_relation(self, resource_id, payload, actor, create):
        if self.fail_relations:
            raise Neo4jError("ConstraintValidationFailed")
        assert payload.from_id in self.knowledge, "relation endpoint must exist"
        assert payload.to in self.knowledge, "relation endpoint must exist"
        self.relations[resource_id] = payload
        return payload


def seed(db, *, relation_endpoint: str = "ConcurrentHashMap"):
    with db.session_factory() as session:
        session.add(
            Document(
                id="doc-1",
                name="并发笔记.md",
                original_name="并发笔记.md",
                scope="Java",
                description="",
                object_key="doc-1.md",
                byte_size=120,
                sha256="0" * 64,
                status="TEXT_READY",
                stage="正文已提取",
                progress=100,
                segments=SEGMENTS,
                uploaded_by="test-admin",
                extraction_status="READY",
            )
        )
        session.add_all(
            [
                KnowledgeCandidate(
                    id="c-1",
                    document_id="doc-1",
                    kind="CONCEPT",
                    name="HashMap",
                    payload={
                        "name": "HashMap",
                        "aliases": "",
                        "semanticKey": "java:hashmap",
                        "summary": "基于哈希表的映射实现",
                        "topic": "集合",
                    },
                    evidence=SEGMENTS[:1],
                    status="PENDING",
                ),
                KnowledgeCandidate(
                    id="c-2",
                    document_id="doc-1",
                    kind="CONCEPT",
                    name="ConcurrentHashMap",
                    payload={
                        "name": "ConcurrentHashMap",
                        "aliases": "",
                        "semanticKey": "java:concurrenthashmap",
                        "summary": "并发安全的映射实现",
                        "topic": "集合",
                    },
                    evidence=SEGMENTS[1:],
                    status="PENDING",
                ),
                KnowledgeCandidate(
                    id="c-3",
                    document_id="doc-1",
                    kind="RELATION",
                    name="HashMap → ConcurrentHashMap",
                    payload={
                        "from": "HashMap",
                        "to": relation_endpoint,
                        "type": "CONTRASTS_WITH",
                        "explanation": "并发语义不同",
                    },
                    evidence=SEGMENTS[1:],
                    status="PENDING",
                ),
            ]
        )
        session.commit()


def test_bulk_approval_creates_graph_entries_in_order(api):
    client, db, _ = api
    headers = login(client)
    graph = FakeGraph()
    client.app.state.graph = graph
    seed(db)

    result = client.post(
        "/api/v1/admin/documents/doc-1/candidates/approve",
        json={"publish": True},
        headers=headers,
    )
    assert result.status_code == 200, result.text
    assert result.json()["approved"] == 3, result.text
    assert result.json()["blocked"] == []

    assert len(graph.knowledge) == 2
    assert len(graph.relations) == 1
    assert graph.sources, "approved knowledge must cite a document source"
    assert all(item.status == "PUBLISHED" for item in graph.knowledge.values())

    detail = client.get("/api/v1/admin/documents/doc-1", headers=headers).json()
    assert len(detail["knowledgeIds"]) == 2
    assert len(detail["relationIds"]) == 1
    with db.session_factory() as session:
        jobs = session.execute(select(LearningJob, LearningProfile).join(LearningProfile)).all()
        assert len(jobs) == 2
        for job, profile in jobs:
            assert profile.knowledge_id in detail["knowledgeIds"]
            assert profile.document_id == "doc-1"
            assert job.status == "QUEUED"
            assert job.input_hash == compute_input_hash(
                knowledge_id=profile.knowledge_id,
                context="doc-1",
                technology_version="unspecified",
                document_revision=f"{'0' * 64}:",
            )
    for knowledge_id in detail["knowledgeIds"]:
        response = client.get(f"/api/v1/admin/knowledge/{knowledge_id}/learning?documentId=doc-1")
        assert response.json()["state"] == "QUEUED"


def test_relation_without_endpoint_is_blocked(api):
    client, db, _ = api
    headers = login(client)
    graph = FakeGraph()
    client.app.state.graph = graph
    seed(db, relation_endpoint="Redis")

    result = client.post(
        "/api/v1/admin/documents/doc-1/candidates/approve",
        json={},
        headers=headers,
    )
    assert result.status_code == 200
    assert result.json()["approved"] == 2
    blocked = result.json()["blocked"]
    assert len(blocked) == 1 and "Redis" in blocked[0]["message"]
    assert not graph.relations


def test_rejected_candidate_cannot_be_approved(api):
    client, db, _ = api
    headers = login(client)
    client.app.state.graph = FakeGraph()
    seed(db)

    assert (
        client.post(
            "/api/v1/admin/candidates/c-1/reject",
            json={"reason": "不是面试重点"},
            headers=headers,
        ).status_code
        == 200
    )
    response = client.post(
        "/api/v1/admin/candidates/c-1/approve", json={}, headers=headers
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CANDIDATE_REJECTED"


def test_bulk_approval_skips_semantic_expansion(api):
    client, db, _ = api
    headers = login(client)
    client.app.state.graph = FakeGraph()
    seed(db)
    with db.session_factory() as session:
        for candidate_id, relation_type in (
            ("c-4", "CONTRASTS_WITH"),
            ("c-5", "REQUIRES"),
        ):
            session.add(
                KnowledgeCandidate(
                    id=candidate_id,
                    document_id="doc-1",
                    kind="RELATION",
                    name="HashMap → ConcurrentHashMap 扩展",
                    payload={
                        "from": "HashMap",
                        "to": "ConcurrentHashMap",
                        "type": relation_type,
                        "explanation": "模型依据定义推断",
                    },
                    evidence=SEGMENTS[1:],
                    status="PENDING",
                    origin="EXPAND",
                    level=1,
                )
            )
        session.commit()

    path = "/api/v1/admin/documents/doc-1/candidates/approve"
    result = client.post(
        path,
        json={},
        headers=headers,
    ).json()
    assert result["approved"] == 3
    assert result["skipped"] == 2

    pending = client.get(
        "/api/v1/admin/documents/doc-1/candidates",
        params={"status": "PENDING"},
        headers=headers,
    ).json()
    assert {item["id"] for item in pending["items"]} == {"c-4", "c-5"}
    assert pending["items"][0]["origin"] == "EXPAND"
    assert pending["items"][0]["level"] == 1

    invalid = client.post(path, json={"candidateIds": ["c-4", "c-1"]})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_EXPANSION_SELECTION"
    assert len(client.app.state.graph.relations) == 1

    selected = client.post(path, json={"candidateIds": ["c-4", "c-4"]})
    assert selected.status_code == 200, selected.text
    assert selected.json() == {"approved": 1, "skipped": 0, "blocked": []}
    assert len(client.app.state.graph.relations) == 2
    repeated = client.post(path, json={"candidateIds": ["c-4"]})
    assert repeated.json() == {"approved": 0, "skipped": 1, "blocked": []}

    pending = client.get("/api/v1/admin/documents/doc-1/candidates").json()
    assert [item["id"] for item in pending["items"]] == ["c-5"]


def test_duplicate_semantic_key_links_instead_of_failing(api):
    client, db, _ = api
    headers = login(client)
    graph = FakeGraph()
    client.app.state.graph = graph
    seed(db)
    with db.session_factory() as session:
        session.add(
            KnowledgeCandidate(
                id="c-5",
                document_id="doc-1",
                kind="CONCEPT",
                name="HashMap 实现",
                payload={
                    "name": "HashMap 实现",
                    "aliases": "",
                    "semanticKey": "java:hashmap",
                    "summary": "模型给了与 HashMap 相同的语义标识",
                    "topic": "集合",
                },
                evidence=SEGMENTS[:1],
                status="PENDING",
            )
        )
        session.commit()

    result = client.post(
        "/api/v1/admin/documents/doc-1/candidates/approve",
        json={},
        headers=headers,
    ).json()
    assert result["blocked"] == []
    assert result["approved"] == 4
    # HashMap, ConcurrentHashMap — the duplicate key reuses the first node.
    assert len(graph.knowledge) == 2
    with db.session_factory() as session:
        fifth = session.get(KnowledgeCandidate, "c-5")
        first = session.get(KnowledgeCandidate, "c-1")
        assert fifth.status == "APPROVED"
        assert fifth.created_knowledge_id == first.created_knowledge_id


def test_approval_uses_semantic_key_and_document_local_endpoints(api):
    client, db, _ = api
    headers = login(client)
    graph = FakeGraph()
    client.app.state.graph = graph
    seed(db)
    with db.session_factory.begin() as session:
        candidate = session.get(KnowledgeCandidate, "c-1")
        candidate.matched_id = "outside-scope"

    assert (
        client.post(
            "/api/v1/admin/candidates/c-1/approve", json={}, headers=headers
        ).status_code
        == 200
    )
    with db.session_factory() as session:
        local_id = session.get(KnowledgeCandidate, "c-1").created_knowledge_id
    assert local_id != "outside-scope"
    assert graph.knowledge[local_id].semantic_key == "java:hashmap"
    local = graph.knowledge.pop(local_id)
    graph.knowledge["outside-scope"] = local.model_copy(
        update={"semantic_key": "another:hashmap"}
    )
    graph.knowledge[local_id] = local

    result = client.post(
        "/api/v1/admin/documents/doc-1/candidates/approve", json={}, headers=headers
    ).json()
    assert result["blocked"] == []
    relation = next(iter(graph.relations.values()))
    assert local_id in {relation.from_id, relation.to}
    assert "outside-scope" not in {relation.from_id, relation.to}


def test_bulk_approval_isolates_a_graph_write_failure(api):
    client, db, _ = api
    headers = login(client)
    graph = FakeGraph()
    client.app.state.graph = graph
    seed(db)
    graph.fail_relations = True

    result = client.post(
        "/api/v1/admin/documents/doc-1/candidates/approve",
        json={},
        headers=headers,
    ).json()
    assert result["approved"] == 2
    assert len(result["blocked"]) == 1
    assert "冲突" in result["blocked"][0]["message"]
    # The concepts stayed approved despite the failing relation.
    assert len(graph.knowledge) == 2


def test_approval_publishes_by_default(api):
    """Review and publish are one action in the UI, so the API defaults to it."""
    client, db, _ = api
    headers = login(client)
    graph = FakeGraph()
    client.app.state.graph = graph
    seed(db)

    result = client.post(
        "/api/v1/admin/documents/doc-1/candidates/approve",
        json={},
        headers=headers,
    ).json()
    assert result["approved"] == 3
    assert all(item.status == "PUBLISHED" for item in graph.knowledge.values())


def test_approval_as_draft_does_not_queue_learning(api):
    client, db, _ = api
    login(client)
    client.app.state.graph = FakeGraph()
    seed(db)

    response = client.post("/api/v1/admin/candidates/c-1/approve", json={"publish": False})

    assert response.status_code == 200
    with db.session_factory() as session:
        assert session.scalar(select(LearningJob.id)) is None


def test_candidate_list_exposes_evidence(api):
    client, db, _ = api
    headers = login(client)
    client.app.state.graph = FakeGraph()
    seed(db)

    page = client.get(
        "/api/v1/admin/documents/doc-1/candidates", headers=headers
    ).json()
    assert page["total"] == 3
    concepts = {
        item["name"]: item for item in page["items"] if item["kind"] == "CONCEPT"
    }
    assert concepts["HashMap"]["evidence"][0]["locator"] == "第 1 行"
    assert concepts["HashMap"]["status"] == "PENDING"
    assert concepts["HashMap"]["matched"] is False
