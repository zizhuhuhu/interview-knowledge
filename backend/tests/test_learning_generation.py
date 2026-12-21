"""P2 tests: policy ordering, context recall, generation and reference guards."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.learning_context import build_context, recall_quotes, recall_sections
from app.learning_generator import LearningGenerator
from app.learning_policy import load_policies
from app.learning_schemas import LearningPayload
from app.models import Document
from app.reference_sources import ReferenceRejected, validate_url

FIXTURE = Path(__file__).parent / "fixtures" / "learning" / "arraylist.json"

SEGMENTS = [
    {"index": 1, "locator": "第 3 行", "text": "## 1. 集合框架"},
    {
        "index": 2,
        "locator": "第 5 行",
        "text": "ArrayList 是动态数组实现的 List，支持按下标随机访问。",
    },
    {
        "index": 3,
        "locator": "第 9 行",
        "text": "2. ArrayList 和 LinkedList 有什么区别？LinkedList 是双向链表，按索引定位需要遍历。",
    },
    {"index": 4, "locator": "第 30 行", "text": "## 2. 扩容"},
    {"index": 5, "locator": "第 31 行", "text": "ArrayList 容量不足时会扩容并复制元素。"},
]


WIDGET_SEGMENTS = [
    {"index": 1, "locator": "第 1 行", "text": "## Widget 概述"},
    {
        "index": 2,
        "locator": "第 2 行",
        "text": "Widget 是自定义组件，支持按名称访问，创建成本较低。",
    },
]


class FakeGraph:
    def __init__(self, neighbors: list[dict] | None = None):
        self.neighbors = neighbors or []

    def read(self, operation, *args):
        return self.neighbors


class FakeModel:
    def __init__(self, payloads: list[dict]):
        self.payloads = list(payloads)
        self.calls = 0

    def complete_json(self, system: str, user: str) -> dict:
        self.calls += 1
        return self.payloads[min(self.calls - 1, len(self.payloads) - 1)]


def document(db, *, name: str = "collection.md", doc_id: str = "doc-learning", segments=None) -> str:
    with db.session_factory() as session:
        session.add(
            Document(
                id=doc_id,
                name=name,
                original_name=name,
                scope="java集合框架",
                object_key=f"objects/{doc_id}",
                byte_size=2048,
                sha256="b" * 64,
                status="TEXT_READY",
                segment_count=len(segments or SEGMENTS),
                segments=segments or SEGMENTS,
                knowledge_ids=["k-arraylist"],
                relation_ids=[],
                uploaded_by="test-admin",
            )
        )
        session.commit()
    return doc_id


def basic_payload(support: str = "ev-doc-1") -> dict:
    return {
        "dimensions": [
            {
                "id": "basics",
                "items": [
                    {
                        "id": "arraylist-identity",
                        "title": "动态数组实现的 List",
                        "summary": "ArrayList 用数组保存元素，支持按下标访问。",
                        "priority": "CORE",
                        "order": 0,
                        "origins": ["DOCUMENT"],
                        "reasonCodes": ["SOURCE_STARRED_QUESTION"],
                        "relatedConcepts": [],
                        "bodyMarkdown": "ArrayList 以数组保存元素，按下标访问是常数时间。",
                        "claims": [
                            {
                                "id": "cl-1",
                                "text": "ArrayList 是动态数组实现的 List。",
                                "origin": "DOCUMENT",
                                "supportIds": [support],
                                "contextIds": [],
                                "verification": "VERIFIED_DOCUMENT",
                                "applicableVersions": ["java21"],
                            }
                        ],
                        "comparison": None,
                        "codeExamples": [],
                        "caveats": [],
                    }
                ],
            },
            {"id": "mechanism", "items": []},
            {"id": "practice", "items": []},
            {"id": "comparison", "items": []},
            {"id": "prerequisites", "items": []},
            {"id": "advanced", "items": []},
        ]
    }


def test_policy_puts_linkedlist_first_for_arraylist() -> None:
    policy = load_policies()
    concept = policy.concept("java:java.util.arraylist")
    assert concept is not None
    names = [peer.name for peer in concept.peers]
    assert names[0] == "LinkedList"
    assert names[1] == "CopyOnWriteArrayList"
    assert len(concept.reference_urls) == 2


def test_unknown_concept_has_no_policy() -> None:
    policy = load_policies()
    assert policy.concept("redis:list") is None


def test_recall_sections_prefers_matching_sections() -> None:
    sections = recall_sections(SEGMENTS, ["ArrayList", "LinkedList"])
    assert sections
    assert any("随机访问" in section.text for section in sections)
    assert any("LinkedList" in section.text for section in sections)


def test_quotes_are_verbatim_prefixes() -> None:
    quotes = recall_quotes(SEGMENTS, ["ArrayList"])
    assert quotes
    for quote in quotes:
        assert any(quote.text in segment["text"] for segment in SEGMENTS)


def test_context_builds_recommendations_from_policy(api) -> None:
    _client, db, _ = api
    policy = load_policies()
    knowledge = {
        "id": "k-arraylist",
        "name": "ArrayList",
        "semanticKey": "java:java.util.arraylist",
        "topic": "集合",
    }
    with db.session_factory() as session:
        doc = session.get(Document, document(db))
    context = build_context(
        knowledge=knowledge,
        document=doc,
        graph=FakeGraph(),
        policy=policy,
        technology_version="java21",
    )
    assert context.recommendations[0].name == "LinkedList"
    assert context.recommendations[0].priority == "CORE"
    assert context.quotes


def test_generator_assembles_server_side_evidence(api) -> None:
    _client, db, settings = api
    doc_id = document(db, name="widget.md", doc_id="doc-widget", segments=WIDGET_SEGMENTS)
    model = FakeModel([basic_payload()])
    generator = LearningGenerator(model, db, FakeGraph(), settings)

    payload = generator.generate(
        {
            "id": "k-arraylist",
            "name": "Widget",
            "semanticKey": "custom:widget",
            "topic": "自定义",
        },
        document_id=doc_id,
        technology_version="java21",
    )

    assert model.calls == 1
    assert isinstance(payload, LearningPayload)
    assert payload.evidence[0].kind.value == "DOCUMENT"
    assert payload.dimensions[0].items[0].claims[0].supportIds == ["ev-doc-1"]


def test_generator_repairs_a_bad_reference_once(api) -> None:
    _client, db, settings = api
    doc_id = document(db, name="widget.md", doc_id="doc-widget", segments=WIDGET_SEGMENTS)
    model = FakeModel([basic_payload("ev-missing"), basic_payload("ev-doc-1")])
    generator = LearningGenerator(model, db, FakeGraph(), settings)

    payload = generator.generate(
        {
            "id": "k-arraylist",
            "name": "Widget",
            "semanticKey": "custom:widget",
            "topic": "自定义",
        },
        document_id=doc_id,
        technology_version="java21",
    )

    assert model.calls == 2
    assert payload.dimensions[0].items[0].claims[0].supportIds == ["ev-doc-1"]


def test_reference_urls_are_allow_listed() -> None:
    with pytest.raises(ReferenceRejected):
        validate_url("http://docs.oracle.com/en/java/")
    with pytest.raises(ReferenceRejected):
        validate_url("https://example.com/doc")
    with pytest.raises(ReferenceRejected):
        validate_url("https://127.0.0.1/doc")


def test_golden_fixture_still_matches_schema() -> None:
    payload = LearningPayload.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    assert payload.dimensions[3].id.value == "comparison"


def test_broken_comparison_rows_are_dropped_not_regenerated(api) -> None:
    _client, db, settings = api
    doc_id = document(db, name="widget.md", doc_id="doc-widget", segments=WIDGET_SEGMENTS)
    payload = basic_payload()
    payload["dimensions"][3] = {
        "id": "comparison",
        "items": [
            {
                "id": "widget-vs-gadget",
                "title": "与 Gadget 对比",
                "summary": "比较两种 List 实现的访问与修改成本。",
                "priority": "CORE",
                "order": 0,
                "origins": ["DOCUMENT"],
                "reasonCodes": ["SAME_INTERFACE_ALTERNATIVE"],
                "relatedConcepts": [
                    {
                        "semanticKey": "custom:gadget",
                        "name": "Gadget",
                    },
                    {"semanticKey": "custom:unknown", "name": "Unknown"},
                ],
                "bodyMarkdown": "两种实现取舍不同。",
                "claims": [
                    {
                        "id": "cl-left",
                        "text": "ArrayList 按下标访问是常数时间。",
                        "origin": "DOCUMENT",
                        "supportIds": ["ev-doc-1"],
                        "contextIds": [],
                        "verification": "VERIFIED_DOCUMENT",
                        "applicableVersions": ["java21"],
                    }
                ],
                "comparison": {
                    "peer": {
                        "semanticKey": "custom:gadget",
                        "name": "Gadget",
                    },
                    "purpose": "比较目的",
                    "rows": [
                        {
                            "axis": "按索引访问",
                            "leftClaimId": "cl-left",
                            "rightClaimId": "cl-missing",
                            "decisionClaimIds": [],
                        }
                    ],
                },
                "codeExamples": [],
                "caveats": [],
            }
        ],
    }
    model = FakeModel([payload])
    generator = LearningGenerator(model, db, FakeGraph(), settings)

    result = generator.generate(
        {
            "id": "k-arraylist",
            "name": "Widget",
            "semanticKey": "custom:widget",
            "topic": "自定义",
        },
        document_id=doc_id,
        technology_version="java21",
    )

    # One call is enough: the invalid row and the unknown concept are pruned.
    assert model.calls == 1
    assert generator.last_report["modelCalls"] == 1
    assert generator.last_report["droppedRows"] == 1
    assert generator.last_report["droppedItems"] == 1
    comparison = result.dimensions[3]
    assert comparison.items == []
