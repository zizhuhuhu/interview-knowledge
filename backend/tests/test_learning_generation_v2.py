"""v2 generation normalises model output and reports teaching problems."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr, ValidationError

import app.learning_generator_v2 as module
from app.learning_context import build_context
from app.learning_generator import LearningGenerator
from app.learning_generator_factory import build_generator
from app.learning_generator_v2 import (
    LearningGenerationError,
    LearningGeneratorV2,
    build_payload,
    content_report,
    normalise_output,
    subject_slug,
)
from app.learning_policy import Recommendation, load_policies
from app.learning_v2 import LearningPayloadV2
from app.models import Document, DocumentLearningOutline

FIXTURE = Path(__file__).parent / "fixtures" / "learning" / "arraylist_v2.json"
KNOWLEDGE = {
    "id": "k-arraylist",
    "name": "ArrayList",
    "semanticKey": "java:java.util.arraylist",
}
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
        "text": "LinkedList 是双向链表，按索引定位需要遍历，两端增删只改指针。",
    },
    {"index": 4, "locator": "第 30 行", "text": "## 2. 扩容"},
    {
        "index": 5,
        "locator": "第 31 行",
        "text": "ArrayList 容量不足时会扩容并复制原数组元素。",
    },
]


class FakeGraph:
    def __init__(self, neighbors=None):
        self.neighbors = neighbors or []

    def read(self, operation, *args):
        if operation.__name__ == "read_facts":
            return [], []
        return self.neighbors


class FakeModel:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = 0

    def complete_json(self, system: str, user: str) -> dict:
        self.calls += 1
        return self.payloads[min(self.calls - 1, len(self.payloads) - 1)]


def test_comparison_candidates_follow_the_actual_pair():
    from app.learning_policy import load_policies, recommend

    policy = load_policies()
    nodes = [
        {"semanticKey": key, "name": name}
        for key, name in (
            ("java:thread", "线程"),
            ("java:mark-word", "Mark Word"),
            ("java:monitorexit", "monitorexit"),
            ("java:synchronized", "synchronized"),
            ("java:volatile", "volatile"),
            ("java:reentrantlock", "ReentrantLock"),
        )
    ]
    headings = [
        "单线程下不加volatile和加volatile性能开销有很大区别吗？",
        "volatile 和 synchronized 的区别？",
    ]
    volatile = recommend(
        policy,
        center_key="java:volatile",
        center_name="volatile",
        headings=headings,
        document_concepts=nodes,
    )
    synchronized = recommend(
        policy,
        center_key="java:synchronized",
        center_name="synchronized",
        headings=headings,
        document_concepts=nodes,
    )

    assert [peer.name for peer in volatile] == ["synchronized"]
    assert [peer.name for peer in synchronized] == ["ReentrantLock"]
    assert synchronized[0].priority == "CORE"


def test_document_comparison_uses_distinct_named_objects():
    from app.learning_policy import load_policies, recommend

    nodes = [
        {"semanticKey": "x:thread", "name": "线程"},
        {"semanticKey": "x:pool", "name": "线程池"},
        {"semanticKey": "x:semaphore", "name": "信号量"},
    ]
    peers = recommend(
        load_policies(),
        center_key="x:semaphore",
        center_name="信号量",
        headings=["线程池与信号量的区别"],
        document_concepts=nodes,
    )

    assert [peer.name for peer in peers] == ["线程池"]


def test_dialogue_heading_requires_a_parallel_explanation():
    from app.comparison_evidence import comparison_headings
    from app.learning_policy import Policy, recommend

    segments = [
        {"text": "### 42.🌟聊聊悲观锁和乐观锁？（补充）"},
        {"text": "悲观锁认为冲突常见，更新之前加锁。"},
        {"text": "乐观锁假设冲突较少，更新时验证版本。"},
        {"text": "### 聊聊 synchronized 和 Mark Word？"},
        {"text": "Mark Word 用于存储对象运行时数据。"},
    ]
    headings = comparison_headings(segments)
    assert headings == ["42.🌟聊聊悲观锁和乐观锁？（补充）"]
    nodes = [
        {"semanticKey": "java:pessimistic-lock", "name": "悲观锁"},
        {"semanticKey": "java:optimistic-lock", "name": "乐观锁"},
    ]
    for center, other in (nodes, nodes[::-1]):
        peers = recommend(
            Policy("test", "java21", {}),
            center_key=center["semanticKey"],
            center_name=center["name"],
            headings=headings,
            document_concepts=nodes,
        )
        assert [peer.semantic_key for peer in peers] == [other["semanticKey"]]


def test_curated_lock_pairs_are_bidirectional_and_domain_scoped():
    from app.learning_policy import load_policies, recommend

    policy = load_policies()
    for namespace, separator in (("java", "-"), ("mysql", "_")):
        left = f"{namespace}:pessimistic{separator}lock"
        right = f"{namespace}:optimistic{separator}lock"
        for center, peer in ((left, right), (right, left)):
            peers = recommend(policy, center_key=center, center_name="")
            assert [(item.semantic_key, item.priority) for item in peers] == [
                (peer, "CORE")
            ]
    assert (
        recommend(policy, center_key="other:pessimistic-lock", center_name="悲观锁")
        == []
    )


def raw_fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def context_of(api, document_id="doc-v2gen", segments=None):
    _client, db, _ = api
    with db.session_factory() as session:
        session.add(
            Document(
                id=document_id,
                name="collection.md",
                original_name="collection.md",
                scope="java集合框架",
                object_key=f"objects/{document_id}",
                byte_size=2048,
                sha256="c" * 64,
                status="TEXT_READY",
                segment_count=len(segments or SEGMENTS),
                segments=segments or SEGMENTS,
                knowledge_ids=["k-arraylist"],
                relation_ids=[],
                uploaded_by="test-admin",
            )
        )
        session.commit()
        document = session.get(Document, document_id)
    return build_context(
        knowledge=KNOWLEDGE,
        document=document,
        graph=FakeGraph(),
        policy=load_policies(),
        technology_version="java21",
    )


def test_subject_slug_is_ascii_and_stable():
    assert subject_slug("ArrayList") == "arraylist"
    assert subject_slug("HashMap") == "hashmap"
    assert subject_slug("红黑树") == "concept"


def settings_for(schema: str = "learning.v1", model: str = "deepseek-flash"):
    return SimpleNamespace(
        llm_base_url="https://api.deepseek.com",
        llm_api_key=SecretStr("k" * 32),
        llm_model=model,
        llm_timeout_seconds=60,
        llm_json_mode=True,
        llm_max_tokens=16384,
        llm_thinking="disabled",
        learning_schema=schema,
    )


def test_factory_returns_no_generator_without_a_model():
    assert build_generator(settings_for(model=""), None, None) is None


def test_factory_selects_the_configured_schema():
    assert isinstance(build_generator(settings_for(), None, None), LearningGenerator)
    assert isinstance(
        build_generator(settings_for("learning.v2"), None, None), LearningGeneratorV2
    )


def test_normalise_injects_evidence_and_keeps_five_articles(api):
    context = context_of(api)
    cleaned, notes = normalise_output(raw_fixture(), context, [])
    assert [item["id"] for item in cleaned["dimensions"]] == [
        "basics",
        "mechanism",
        "practice",
        "comparison",
        "prerequisites",
        "advanced",
    ]
    presentations = [item["presentation"] for item in cleaned["dimensions"]]
    assert presentations.count("ARTICLE") == 5
    assert presentations.count("COMPARISONS") == 1
    evidence_ids = {item["id"] for item in cleaned["evidence"]}
    assert evidence_ids and all(item.startswith("ev-doc-") for item in evidence_ids)
    # Model-supplied evidence ids are not trusted: claims fall back to UNVERIFIED.
    assert notes["demotedClaims"] > 0
    payload = LearningPayloadV2.model_validate(
        {
            "schemaVersion": "learning.v2",
            "knowledgeId": "k-arraylist",
            "centerSemanticKey": "java:java.util.arraylist",
            "technologyVersion": "java21",
            "dimensions": cleaned["dimensions"],
            "evidence": cleaned["evidence"],
        }
    )
    assert len(payload.dimensions) == 6


def test_normalise_drops_unknown_peers_and_rewrites_objective_keys(api):
    raw = raw_fixture()
    raw["dimensions"][3]["items"][0]["peer"] = {
        "semanticKey": "custom:unknown",
        "name": "Unknown",
    }
    raw["dimensions"][1]["article"]["sections"][0]["objectiveKey"] = "Bad Key"
    context = context_of(api)
    cleaned, notes = normalise_output(raw, context, [])
    comparison = cleaned["dimensions"][3]
    assert all(
        item["peer"]["semanticKey"].startswith("java:java.util.")
        for item in comparison["items"]
    )
    assert notes["droppedComparisons"] >= 1
    objective = cleaned["dimensions"][1]["article"]["sections"][0]["objectiveKey"]
    assert objective.startswith("arraylist.")


def test_content_report_flags_meta_writing_and_misplaced_comparison(api):
    raw = raw_fixture()
    practice = next(item for item in raw["dimensions"] if item["id"] == "practice")
    practice["state"] = "READY"
    practice["article"] = {
        "id": "practice",
        "title": "ArrayList 的应用实践",
        "interviewAnswer": {
            "text": "回答时应该先说 ArrayList，再说 LinkedList，注意不要编造性能结论。",
            "claimIds": [],
        },
        "sections": [
            {
                "id": "usage",
                "objectiveKey": "arraylist.usage",
                "title": "常见用法",
                "bodyMarkdown": "ArrayList 和 LinkedList 相比，随机访问更快，对比之下更适合读多写少。",
                "claimIds": [],
                "sourceConceptIds": [],
                "codeExamples": [],
            }
        ],
        "followUps": [],
        "relatedConcepts": [],
        "claims": [],
    }
    context = context_of(api)
    payload, _notes = build_payload(raw, context, [])
    report = content_report(payload, context)
    assert report.metaWritingIssues
    assert any(
        issue["dimension"] == "practice" for issue in report.dimensionMisplacements
    )


def test_meta_sentences_are_stripped_and_recorded(api):
    raw = raw_fixture()
    advanced = next(item for item in raw["dimensions"] if item["id"] == "advanced")
    advanced["article"]["interviewAnswer"]["text"] = (
        "ArrayList 的扩容倍率取决于具体 JDK 实现。回答时要区分单次 O(n) 和均摊 O(1)。"
    )
    context = context_of(api)
    cleaned, notes = normalise_output(raw, context, [])
    text = cleaned["dimensions"][-1]["article"]["interviewAnswer"]["text"]
    assert "回答时" not in text
    assert "扩容倍率取决于具体 JDK 实现" in text
    assert notes["strippedMetaSentences"] >= 1


def test_growth_factor_without_version_is_reported(api):
    raw = raw_fixture()
    mechanism = next(item for item in raw["dimensions"] if item["id"] == "mechanism")
    mechanism["article"]["sections"][1]["bodyMarkdown"] = (
        "容量不足时新容量是原容量的 1.5 倍，并复制原有元素。"
    )
    context = context_of(api)
    payload, _notes = build_payload(raw, context, [])
    report = content_report(payload, context)
    assert any(
        issue["detail"] == "扩容倍率缺少 JDK 版本前提"
        for issue in report.technicalIssues
    )


def test_generator_returns_v2_payload_and_quality_report(api):
    _client, db, settings = api
    context_of(api)
    generator = LearningGeneratorV2(
        FakeModel([raw_fixture()]), db, FakeGraph(), settings
    )
    payload = generator.generate(
        KNOWLEDGE, document_id="doc-v2gen", technology_version="java21"
    )
    assert isinstance(payload, LearningPayloadV2)
    assert generator.last_report["modelCalls"] == 1
    assert generator.last_report["repaired"] is False
    assert "contentIssues" in generator.last_report


def test_generator_repairs_once_then_succeeds(api, monkeypatch):
    _client, db, settings = api
    context_of(api)
    with db.session_factory.begin() as session:
        session.add(
            DocumentLearningOutline(
                id="outline-v2gen",
                document_id="doc-v2gen",
                outline_version=1,
                input_hash="a" * 64,
                payload={},
            )
        )
    try:
        LearningPayloadV2.model_validate({})
    except ValidationError as error:
        captured = error
    real = module.build_payload
    calls = {"count": 0}

    def flaky(raw, context, references):
        calls["count"] += 1
        if calls["count"] == 1:
            raise captured
        return real(raw, context, references)

    monkeypatch.setattr(module, "build_payload", flaky)
    generator = LearningGeneratorV2(
        FakeModel([raw_fixture(), raw_fixture()]), db, FakeGraph(), settings
    )
    payload = generator.generate(
        KNOWLEDGE, document_id="doc-v2gen", technology_version="java21"
    )
    assert isinstance(payload, LearningPayloadV2)
    assert payload.outlineVersionId == "outline-v2gen"
    assert payload.outlineInputHash == "a" * 64
    assert generator.last_report["modelCalls"] == 2
    assert generator.last_report["repaired"] is True


def test_domain_basics_can_briefly_distinguish_a_peer(api):
    raw = raw_fixture()
    context = context_of(api)
    context.center_name = "ZSet"
    context.center_semantic_key = "redis:skiplist"
    context.subject_title = "有序集合与跳表"
    context.recommendations = [
        Recommendation("redis:list", "List", "SUPPLEMENTARY", (), (), True)
    ]
    raw["dimensions"][1]["article"]["interviewAnswer"]["text"] = (
        "有序集合与跳表通过分层指针定位成员，并按照有序集合存储的分数执行范围查询。"
    )
    section = raw["dimensions"][0]["article"]["sections"][0]
    section["bodyMarkdown"] = "有序集合按分数排序。与 List 相比，它支持按分数检索。"
    payload, _ = build_payload(raw, context, [])
    report = content_report(payload, context)
    assert not report.dimensionMisplacements
    assert not any(
        issue["dimension"] == "mechanism" for issue in report.missingObjectives
    )

    section["title"] = "与 List 的对比"
    payload, _ = build_payload(raw, context, [])
    assert content_report(payload, context).dimensionMisplacements


def test_mechanism_accepts_standard_hyphen_in_concept_name(api):
    raw = raw_fixture()
    context = context_of(api)
    context.center_name = "fail—fast"
    raw["dimensions"][1]["article"]["interviewAnswer"]["text"] = (
        "fail-fast 迭代器检测到结构性修改时，会尽力尽早报告异常。"
    )
    payload, _ = build_payload(raw, context, [])
    assert not any(
        issue["dimension"] == "mechanism"
        for issue in content_report(payload, context).missingObjectives
    )


def test_generator_fails_when_repair_does_not_validate(api, monkeypatch):
    _client, db, settings = api
    context_of(api)
    try:
        LearningPayloadV2.model_validate({})
    except ValidationError as error:
        captured = error

    def broken(raw, context, references):
        raise captured

    monkeypatch.setattr(module, "build_payload", broken)
    generator = LearningGeneratorV2(
        FakeModel([raw_fixture(), raw_fixture()]), db, FakeGraph(), settings
    )
    with pytest.raises(LearningGenerationError):
        generator.generate(
            KNOWLEDGE, document_id="doc-v2gen", technology_version="java21"
        )


def test_content_quality_errors_trigger_repair_instead_of_publication(api, monkeypatch):
    _client, db, settings = api
    context_of(api)
    original = module.content_report
    calls = []

    def report(payload, context):
        result = original(payload, context)
        calls.append(1)
        if len(calls) == 1:
            result.technicalIssues.append({"detail": "错误线程安全结论"})
        return result

    monkeypatch.setattr(module, "content_report", report)
    generator = LearningGeneratorV2(
        FakeModel([raw_fixture(), raw_fixture()]), db, FakeGraph(), settings
    )
    generator.generate(KNOWLEDGE, document_id="doc-v2gen", technology_version="java21")
    assert generator.last_report["repaired"] is True
    assert generator.last_report["modelCalls"] == 2
    assert generator.last_report["contentIssues"] == 0



def test_fulltext_document_terminology_is_not_meta_writing():
    technical = "倒排索引记录词项在文档中出现的位置。文档中没有该词项时，不会命中该索引。"
    assert not module.META_SENTENCE.search(technical)
    assert module.strip_meta_sentences(technical) == (technical, 0)
    assert module.META_SENTENCE.search("文档中未展开这个知识点。")
    assert module.META_SENTENCE.search("文档未说明具体实现。")
