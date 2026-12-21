from conftest import login

from app.errors import AppError
from app.highlights import SourceHighlightIndex, source_highlights
from app.models import Document, KnowledgeCandidate, utcnow
from app.schemas import KnowledgeInput


def segments(*texts):
    return [
        {"index": i + 1, "locator": f"第 {i + 1} 行", "text": text}
        for i, text in enumerate(texts)
    ]


SOURCE = segments(
    "# 集合",
    "## Map",
    "### 8.🌟HashMap 底层结构",
    "HashMap 使用数组和链表。",
    "#### 扩容机制",
    "扩容机制包括数组迁移。",
    "```java\n### ⭐ FakeNode\n```",
    "### 30.HashSet 实现",
    "HashSet 使用 HashMap。",
)


def test_source_stars_inherit_within_question_and_stop_at_next_question():
    index = SourceHighlightIndex(SOURCE)
    assert (
        source_highlights("HashMap", index, [])[0]["heading"] == "8.🌟HashMap 底层结构"
    )
    assert source_highlights("扩容机制", index, [])[0]["locator"] == "第 3 行"
    assert source_highlights("HashSet", index, [{"segmentIndex": 4}]) == []
    assert source_highlights("FakeNode", index, []) == []
    assert source_highlights("ArrayList", index, [{"segmentIndex": 9}]) == []


def test_evidence_can_locate_important_source_without_named_subheading():
    index = SourceHighlightIndex(SOURCE)
    assert source_highlights("链表", index, [{"segmentIndex": 4, "quote": "链表"}])
    assert not source_highlights("链表", index, [])
    # Markdown emphasis and multiplication aren't author stars.
    assert not source_highlights(
        "HashMap",
        SourceHighlightIndex(segments("### **HashMap**", "int x = 3 * 4;")),
        [],
    )


def test_mixed_segment_quote_uses_its_actual_heading():
    index = SourceHighlightIndex(
        segments("### 🌟重点题\n重点句。\n### 普通题\n普通句。")
    )
    assert source_highlights(
        "机制甲", index, [{"segmentIndex": 1, "quote": "重点句。"}]
    )
    assert not source_highlights(
        "机制乙", index, [{"segmentIndex": 1, "quote": "普通句。"}]
    )


class CatalogGraph:
    def __init__(self):
        self.nodes = {
            identifier: {
                **KnowledgeInput(
                    name=name, semantic_key=f"java:{name.lower()}", summary="测试定义"
                ).model_dump(by_alias=True),
                "id": identifier,
                "updatedAt": "2026-12-04T00:00:00Z",
            }
            for identifier, name in [("map", "HashMap"), ("set", "HashSet")]
        }

    def get(self, label, identifier):
        if identifier not in self.nodes:
            raise AppError(404, "NOT_FOUND", "未找到知识点")
        return self.nodes[identifier]

    def list_nodes(self, label, page, page_size, **filters):
        items = [
            node
            for node in self.nodes.values()
            if filters.get("ids") is None or node["id"] in filters["ids"]
        ]
        return items, len(items)

    def save_knowledge(self, resource_id, payload, actor, create):
        self.nodes[resource_id] = {
            **payload.model_dump(by_alias=True),
            "id": resource_id,
            "updatedAt": "2026-12-04T00:00:00Z",
        }
        return self.nodes[resource_id]


def test_api_highlights_are_read_only_document_scoped_and_survive_edits(api):
    client, database, _ = api
    client.app.state.graph = CatalogGraph()
    with database.session_factory() as db:
        for i, (source, deleted, status) in enumerate(
            [
                (SOURCE, False, "APPROVED"),
                (segments("### HashMap 实现", "普通正文。"), False, "APPROVED"),
                (segments("### 🌟HashSet", "已删除文档。"), True, "APPROVED"),
                (segments("### 🌟HashSet", "未确认候选。"), False, "PENDING"),
            ]
        ):
            doc_id = f"doc-{i}"
            db.add(
                Document(
                    id=doc_id,
                    name=f"source{i}.md",
                    original_name="source.md",
                    object_key=f"{doc_id}.md",
                    byte_size=100,
                    sha256="0" * 64,
                    uploaded_by="test-admin",
                    knowledge_ids=["map", "set"],
                    segments=source,
                    deleted_at=utcnow() if deleted else None,
                )
            )
            for node_id, name in [("map", "HashMap"), ("set", "HashSet")]:
                db.add(
                    KnowledgeCandidate(
                        id=f"{doc_id}-{node_id}",
                        document_id=doc_id,
                        kind="CONCEPT",
                        name=name,
                        status=status,
                        created_knowledge_id=node_id,
                        importance=0.99,
                    )
                )
        db.commit()
    path = "/api/v1/admin/knowledge"
    assert client.get(path).status_code == 401
    login(client)
    nodes = {item["id"]: item for item in client.get(path).json()["items"]}
    assert nodes["map"]["sourceHighlights"][0]["documentId"] == "doc-0"
    assert nodes["set"]["sourceHighlights"] == []  # A high model score isn't a star.
    assert (
        client.get(path + "/map").json()["sourceHighlights"]
        == nodes["map"]["sourceHighlights"]
    )
    assert all(
        not item["sourceHighlights"]
        for item in client.get(path, params={"documentId": "doc-1"}).json()["items"]
    )
    payload = {
        key: value
        for key, value in nodes["map"].items()
        if key not in {"id", "updatedAt", "sourceHighlights", "documentPaths"}
    }
    payload["content"] = "手工补充正文"
    edited = client.put(path + "/map", json=payload)
    assert edited.status_code == 200
    assert edited.json()["sourceHighlights"] == nodes["map"]["sourceHighlights"]
    assert edited.json()["content"] == "手工补充正文"
    assert (
        client.put(path + "/map", json={**payload, "sourceHighlights": []}).status_code
        == 422
    )
