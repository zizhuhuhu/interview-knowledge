from app.models import Document, KnowledgeCandidate, utcnow
from app.schemas import RelationInput
from conftest import login


class RelationGraph:
    def __init__(self):
        self.rows = {
            identifier: {
                **RelationInput(
                    **{"from": "a", "to": "b"},
                    type="USES",
                    explanation="已有说明",
                    source_id="source",
                ).model_dump(by_alias=True),
                "id": identifier,
            }
            for identifier in [
                "extract",
                "expand",
                "deleted",
                "pending",
                "detached",
                "manual",
            ]
        }

    def list_relations(self, page, page_size, **filters):
        return list(self.rows.values()), len(self.rows)

    def get_relation(self, identifier):
        return self.rows[identifier]

    def save_relation(self, identifier, payload, actor, create):
        self.rows[identifier] = {**payload.model_dump(by_alias=True), "id": identifier}
        return self.rows[identifier]


def test_provenance_only_exposes_approved_active_members_and_is_read_only(api):
    client, database, _ = api
    client.app.state.graph = RelationGraph()
    with database.session_factory() as db:
        for identifier in ["extract", "expand", "deleted", "pending", "detached"]:
            db.add(
                Document(
                    id=identifier,
                    name=f"{identifier}.md",
                    original_name="source.md",
                    object_key=f"{identifier}.md",
                    byte_size=10,
                    sha256="0" * 64,
                    uploaded_by="test-admin",
                    relation_ids=[] if identifier == "detached" else [identifier],
                    deleted_at=utcnow() if identifier == "deleted" else None,
                )
            )
            db.add(
                KnowledgeCandidate(
                    id=identifier,
                    document_id=identifier,
                    name="a uses b",
                    kind="RELATION",
                    created_knowledge_id=identifier,
                    origin="EXPAND" if identifier == "expand" else "EXTRACT",
                    status="PENDING" if identifier == "pending" else "APPROVED",
                )
            )
        db.commit()
    path = "/api/v1/admin/relations"
    assert client.get(path).status_code == 401
    login(client)
    rows = {r["id"]: r for r in client.get(path).json()["items"]}
    assert rows["extract"]["sourceOrigins"] == [
        {"documentId": "extract", "origin": "EXTRACT"}
    ]
    assert rows["expand"]["sourceOrigins"][0]["origin"] == "EXPAND"
    for identifier in ["deleted", "pending", "detached", "manual"]:
        assert rows[identifier]["sourceOrigins"] == []
    assert client.get(path + "/expand").json() == rows["expand"]
    payload = {
        k: v for k, v in rows["expand"].items() if k not in {"id", "sourceOrigins"}
    }
    assert (
        client.put(path + "/expand", json={**payload, "sourceOrigins": []}).status_code
        == 422
    )
    edited = client.put(path + "/expand", json={**payload, "explanation": "修改说明"})
    assert edited.status_code == 200
    assert edited.json()["sourceOrigins"] == rows["expand"]["sourceOrigins"]
