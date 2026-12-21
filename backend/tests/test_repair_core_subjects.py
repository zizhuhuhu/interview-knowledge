"""Repair planning must be evidence-first, idempotent and free of model calls."""

from types import SimpleNamespace

import pytest

from app.repair_core_subjects import (
    build_payload,
    decide,
    definition_evidence,
    plan,
    section_evidence,
    text_revision_hash,
    validate_evidence,
)

SEGMENTS = [
    {"index": 0, "locator": "第 1 行", "text": "## 引言\n\n常见集合框架。"},
    {"index": 1, "locator": "第 105 行", "text": "HashMap 是一个基于哈希表的键值对集合。"},
    {
        "index": 2,
        "locator": "第 107 行",
        "text": "LinkedHashMap 在 HashMap 的基础上增加了双向链表来保持插入顺序。",
    },
    {"index": 3, "locator": "第 351 行", "text": "### 8.能说一下 HashMap 的底层数据结构吗？"},
    {
        "index": 4,
        "locator": "第 355 行",
        "text": "JDK 8 中 HashMap 的数据结构是数组+链表+红黑树。",
    },
]


def node(identifier, name, key, topic=""):
    return {"id": identifier, "name": name, "semanticKey": key, "topic": topic}


NODES = [
    node("k-hash", "hash()", "java:java.util.hashmap.hash", "Map"),
    node("k-putval", "putVal", "java:java.util.hashmap.putval", "Map"),
    node("k-resize", "扩容机制", "java:java.util.hashmap.resize", "Map"),
]


def document(segments=None, knowledge_ids=None):
    segments = SEGMENTS if segments is None else segments
    return SimpleNamespace(
        id="doc-1",
        name="collection.md",
        scope="java集合框架",
        segment_count=len(segments),
        segments=list(segments),
        knowledge_ids=[item["id"] for item in NODES]
        if knowledge_ids is None
        else knowledge_ids,
    )


def repair(report):
    assert len(report["repairs"]) == 1
    return report["repairs"][0]


def test_text_revision_hash_tracks_text_not_rendering():
    first = text_revision_hash(SEGMENTS)
    assert first == text_revision_hash(SEGMENTS)
    changed = [dict(segment) for segment in SEGMENTS]
    changed[1]["text"] = "HashMap 是一种键值对集合。"
    assert text_revision_hash(changed) != first


def test_definition_evidence_ignores_claims_and_sibling_classes():
    found = definition_evidence(SEGMENTS, "HashMap")
    assert [entry["segmentIndex"] for entry in found] == [1]
    assert "LinkedHashMap" not in found[0]["quote"]
    assert found[0]["locator"] == "第 105 行"


def test_section_evidence_keeps_verbatim_heading_lines():
    found = section_evidence(SEGMENTS, "HashMap")
    assert [entry["segmentIndex"] for entry in found] == [3]
    assert found[0]["quote"].startswith("### 8.")
    assert found[0]["locator"] == "第 351 行"


def test_quotes_must_appear_verbatim():
    evidence = [{"quote": "HashMap 是一个基于哈希表的键值对集合。", "segmentIndex": 1}]
    assert validate_evidence(SEGMENTS, evidence) == []
    tampered = [{"quote": "HashMap 是一个键值对集合。", "segmentIndex": 1}]
    assert validate_evidence(SEGMENTS, tampered) == ["EVIDENCE_NOT_VERBATIM"]
    assert validate_evidence(SEGMENTS, [{"quote": "x", "segmentIndex": 99}]) == [
        "EVIDENCE_SEGMENT_MISSING"
    ]


def test_decision_prefers_membership_then_existing_node_then_candidates():
    assert decide("k", [], set(), []) == ("CREATE", "MISSING_CORE_SUBJECT")
    assert decide("k", ["a"], {"a"}, []) == ("SKIP", "ALREADY_MEMBER")
    assert decide("k", ["a"], set(), []) == ("LINK", "EXISTING_NODE_OUTSIDE_DOCUMENT")
    assert decide("k", [], set(), ["c"]) == ("SKIP", "APPROVED_CANDIDATE_EXISTS")


def test_plan_creates_an_evidence_backed_candidate():
    report = plan(document(), NODES, [], lookup_existing=lambda key: [])
    item = repair(report)
    assert item["action"] == "CREATE"
    assert item["displayName"] == "HashMap"
    assert item["candidate"]["payload"]["semanticKey"] == "java:java.util.hashmap"
    assert item["candidate"]["payload"]["topic"] == "Map"
    assert item["candidate"]["payload"]["summary"].startswith("HashMap 是一个基于哈希表")
    assert item["validation"]["errors"] == []
    assert validate_evidence(SEGMENTS, item["candidate"]["evidence"]) == []
    assert "能说一下 HashMap 的底层数据结构吗？" in item["sectionTitles"]
    assert report["counts"] == {"CREATE": 1}


def test_plan_links_an_existing_node_instead_of_creating_a_duplicate():
    report = plan(
        document(), NODES, [], lookup_existing=lambda key: ["k-hashmap"]
    )
    item = repair(report)
    assert item["action"] == "LINK"
    assert item["existingKnowledgeIds"] == ["k-hashmap"]


def test_plan_skips_when_the_document_already_has_the_subject():
    report = plan(
        document(knowledge_ids=[item["id"] for item in NODES] + ["k-hashmap"]),
        NODES,
        [],
        lookup_existing=lambda key: ["k-hashmap"],
    )
    assert repair(report)["action"] == "SKIP"
    assert repair(report)["reasonCode"] == "ALREADY_MEMBER"


def test_stale_approved_candidate_does_not_hide_a_missing_graph_node():
    candidates = [
        SimpleNamespace(
            id="c-1",
            name="HashMap",
            status="APPROVED",
            payload={"semanticKey": "Java:Java.Util.HashMap"},
            created_knowledge_id="missing-node",
            matched_id="missing-node",
        )
    ]
    report = plan(document(), NODES, candidates, lookup_existing=lambda key: [])
    item = repair(report)
    assert item["action"] == "CREATE"
    assert item["reasonCode"] == "MISSING_CORE_SUBJECT"


def test_missing_definition_blocks_the_repair():
    segments = [segment for segment in SEGMENTS if segment["index"] != 1]
    report = plan(document(segments=segments), NODES, [], lookup_existing=lambda key: [])
    item = repair(report)
    assert item["action"] == "BLOCK"
    assert "MISSING_DEFINITION_EVIDENCE" in item["validation"]["errors"]


def test_subject_filter_only_plans_the_requested_key():
    report = plan(
        document(),
        NODES,
        [],
        subjects=["java:java.util.treeMap"],
        lookup_existing=lambda key: [],
    )
    assert report["repairs"] == []


def test_payload_marks_the_revision_and_repair_run():
    payload = build_payload(
        "java:java.util.hashmap",
        "HashMap",
        "Map",
        [{"quote": "### 8.标题"}],
        [{"quote": "HashMap 是一个基于哈希表的键值对集合。"}],
        "abc123",
        "run-1",
    )
    assert payload["textRevisionHash"] == "abc123"
    assert payload["repairRunId"] == "run-1"
    assert payload["sectionPath"] == "Map / HashMap"
    assert payload["sections"] == ["### 8.标题"]


def test_payload_summary_is_the_defining_sentence_without_question_numbering():
    payload = build_payload(
        "java:java.util.hashmap",
        "HashMap",
        "Map",
        [],
        [
            {
                "quote": "3. HashMap 是一个基于哈希表的键值对集合。优点是可以根据键的哈希值快速查找到值。"
            }
        ],
        "abc123",
        "run-1",
    )
    assert payload["summary"] == "HashMap 是一个基于哈希表的键值对集合。"

def test_repair_can_use_a_source_alias_while_creating_a_domain_specific_name():
    segments = [
        {"index": 0, "locator": "第 1 行", "text": "## 高可用\n### 主从复制了解吗？"},
        {
            "index": 1,
            "locator": "第 3 行",
            "text": "Redis 的主从复制是指通过异步复制将主节点的数据变更同步到从节点。",
        },
    ]
    outline = {
        "counts": {},
        "groups": [{"id": "group:ha", "title": "持久化与高可用"}],
        "subjects": [
            {
                "id": "subject:redis:replication",
                "subjectKey": "redis:replication",
                "parentId": "group:ha",
            }
        ],
        "missingCoreSubjects": [
            {
                "subjectKey": "redis:replication",
                "displayName": "Redis 主从复制",
                "evidenceName": "主从复制",
                "sectionTitles": ["主从复制了解吗？"],
                "memberKnowledgeIds": [],
            }
        ],
    }
    report = plan(
        document(segments=segments),
        NODES,
        [],
        lookup_existing=lambda key: [],
        outline=outline,
    )
    item = repair(report)
    assert item["action"] == "CREATE"
    assert item["candidate"]["name"] == "Redis 主从复制"
    assert item["candidate"]["payload"]["semanticKey"] == "redis:replication"
    assert item["validation"]["errors"] == []
