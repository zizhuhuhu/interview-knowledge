"""The teaching outline is deterministic: roles and homes must be provable."""

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from app.learning_outline import (
    GROUP_OTHER,
    GROUP_SHARED,
    ROLE_CORE,
    ROLE_DETAIL,
    ROLE_SHARED,
    ROLE_UNRESOLVED,
    display_name,
    heading_titles,
    is_type_name,
    java_target,
    plan,
    support_namespace,
)

SEGMENTS = [
    {
        "index": 0,
        "text": (
            "## 引言\n\n"
            "常见集合框架。\n\n"
            "## List\n\n"
            "ArrayList 是数组实现。LinkedList 是双向链表。\n\n"
            "### 2.ArrayList 和 LinkedList 有什么区别？\n\n"
            "两者用途不同。\n\n"
            "## Map\n\n"
            "HashMap 基于数组、链表和红黑树。ConcurrentHashMap 是并发安全的实现。\n\n"
            "### 8.🌟能说一下 HashMap 的底层数据结构吗？\n\n"
            "HashMap 使用数组、链表和红黑树。\n\n"
            "### 9.LinkedHashMap 保持插入顺序\n\n"
            "LinkedHashMap 继承 HashMap。\n\n"
            "```java\n### 这段不是标题\n```\n"
        ),
    }
]


def node(identifier, name, key, topic=""):
    return {"id": identifier, "name": name, "semanticKey": key, "topic": topic}


NODES = [
    node("k-arraylist", "ArrayList", "java:java.util.arraylist", "List"),
    node("k-element", "elementData", "java:java.util.arraylist.elementdata", "List"),
    node("k-linkedlist", "LinkedList", "java:java.util.linkedlist", "待归类"),
    node("k-hash", "hash()", "java:java.util.hashmap.hash", "Map"),
    node("k-putval", "putVal", "java:java.util.hashmap.putval", "Map"),
    node("k-resize", "扩容机制", "java:java.util.hashmap.resize", "Map"),
    node("k-linkedhashmap", "LinkedHashMap", "java:java.util.linkedhashmap", "Map"),
    node(
        "k-concurrenthashmap",
        "ConcurrentHashMap",
        "java:java.util.concurrent.concurrenthashmap",
        "待归类",
    ),
    node("k-equals", "equals()", "java:java.lang.object.equals", "Map"),
    node("k-collision", "哈希冲突", "java:hash-collision", "Map"),
    node("k-rbtree", "红黑树", "ds:red_black_tree", "索引"),
    node("k-bitwise", "位运算", "java:bitwise-operation", "Map"),
    node("k-unknown", "待定概念", None, "待归类"),
]


@dataclass
class Candidate:
    name: str
    status: str
    created_knowledge_id: str | None = None
    matched_id: str | None = None


def document():
    return SimpleNamespace(
        id="doc-1",
        name="collection.md",
        scope="java集合框架",
        segment_count=len(SEGMENTS),
        segments=SEGMENTS,
        knowledge_ids=[item["id"] for item in NODES],
    )


@pytest.fixture()
def report():
    return plan(document(), NODES, [])


def test_semantic_key_namespace_never_swallows_sibling_classes():
    assert java_target("java:java.util.hashmap.putval") == (
        "java:java.util.hashmap",
        "putval",
    )
    assert java_target("java:java.util.hashmap") == ("java:java.util.hashmap", "")
    assert java_target("java:java.util.linkedhashmap") == (
        "java:java.util.linkedhashmap",
        "",
    )
    assert java_target("java:java.util.concurrent.concurrenthashmap") == (
        "java:java.util.concurrent.concurrenthashmap",
        "",
    )
    assert java_target("java:hash-collision") is None


def test_generic_foundations_are_shared_not_subjects(report):
    roles = {item["knowledgeId"]: item["role"] for item in report["memberships"]}
    assert roles["k-equals"] == ROLE_SHARED
    assert roles["k-collision"] == ROLE_SHARED
    assert roles["k-rbtree"] == ROLE_SHARED
    assert roles["k-bitwise"] == ROLE_SHARED
    assert support_namespace("java:java.lang.object.equals") == "LANGUAGE_CONTRACT"
    assert support_namespace("ds:red_black_tree") == "SUPPORT_NAMESPACE"


def test_details_without_centre_become_a_reported_missing_subject(report):
    missing = {item["subjectKey"]: item for item in report["missingCoreSubjects"]}
    assert "java:java.util.hashmap" in missing
    entry = missing["java:java.util.hashmap"]
    assert entry["displayName"] == "HashMap"
    assert entry["memberNames"] == ["hash()", "putVal", "扩容机制"]
    assert entry["sectionTitles"] == ["能说一下 HashMap 的底层数据结构吗？"]
    assert entry["evidence"] and "HashMap" in entry["evidence"][0]["quote"]
    codes = [conflict["code"] for conflict in report["conflicts"]]
    assert "CORE_SUBJECT_MISSING" in codes


def test_neighbouring_classes_stay_independent_subjects(report):
    subjects = {item["subjectKey"]: item for item in report["subjects"]}
    assert "java:java.util.linkedhashmap" in subjects
    assert "java:java.util.concurrent.concurrenthashmap" in subjects
    assert subjects["java:java.util.linkedhashmap"]["title"] == "LinkedHashMap"
    membership = next(
        item for item in report["memberships"] if item["knowledgeId"] == "k-linkedhashmap"
    )
    assert membership["role"] == ROLE_CORE
    assert membership["primaryUnitId"] == "subject:java:java.util.linkedhashmap"


def test_every_document_member_has_exactly_one_home(report):
    homes: dict[str, list[str]] = {}
    for item in report["memberships"]:
        homes.setdefault(item["knowledgeId"], []).append(item["primaryUnitId"])
    assert set(homes) == {item["id"] for item in NODES}
    assert all(len(units) == 1 and units[0] for units in homes.values())
    assert report["counts"]["roles"][ROLE_CORE] == 4
    assert report["counts"]["roles"][ROLE_DETAIL] == 4
    assert report["counts"]["roles"][ROLE_UNRESOLVED] == 1


def test_unresolved_members_keep_an_explicit_entry(report):
    membership = next(
        item for item in report["memberships"] if item["knowledgeId"] == "k-unknown"
    )
    assert membership["role"] == ROLE_UNRESOLVED
    assert membership["group"] == GROUP_OTHER
    assert report["counts"]["roles"][ROLE_UNRESOLVED] == 1


def test_shared_foundations_join_the_shared_group(report):
    shared = [
        item for item in report["memberships"] if item["role"] == ROLE_SHARED
    ]
    assert shared and all(item["group"] == GROUP_SHARED for item in shared)


def test_headings_in_code_fences_never_become_sections(report):
    titles = [item["title"] for item in report["sections"]]
    assert "这段不是标题" not in titles
    assert "能说一下 HashMap 的底层数据结构吗？" in titles


def test_stale_topic_is_repaired_from_document_text(report):
    membership = next(
        item for item in report["memberships"] if item["knowledgeId"] == "k-linkedlist"
    )
    assert membership["group"] == "List"
    assert membership["role"] == ROLE_CORE


def test_approved_candidate_outside_the_document_is_reported():
    candidates = [
        Candidate("幽灵概念", "APPROVED", created_knowledge_id="k-ghost"),
        Candidate("已合并", "APPROVED", None, matched_id="k-putval"),
        Candidate("已拒绝", "REJECTED", created_knowledge_id="k-ghost2"),
    ]
    result = plan(document(), NODES, candidates)
    reported = [
        conflict
        for conflict in result["conflicts"]
        if conflict["code"] == "CANDIDATE_WITHOUT_MEMBERSHIP"
    ]
    assert [item["detail"] for item in reported] == [
        "候选 幽灵概念 已通过，但不在文档知识成员中"
    ]


def test_display_name_prefers_real_knowledge_then_document_spelling():
    nodes = {"k": node("k", "ArrayList", "java:java.util.arraylist")}
    assert display_name("java:java.util.arraylist", nodes) == "ArrayList"
    assert display_name("java:java.util.hashmap", nodes, SEGMENTS) == "HashMap"
    assert display_name("java:java.util.treemap", nodes, SEGMENTS) == "treemap"


def test_heading_match_respects_class_name_boundaries():
    assert [item["title"] for item in heading_titles(SEGMENTS, "List")] == ["List"]
    assert [item["title"] for item in heading_titles(SEGMENTS, "HashMap")] == [
        "能说一下 HashMap 的底层数据结构吗？"
    ]
    assert is_type_name("HashMap")
    assert not is_type_name("fail—fast")


def test_mechanism_concepts_are_shared_not_subjects():
    nodes = NODES + [node("k-ff", "fail—fast", "java:java.util.fail-fast", "List")]
    doc = document()
    doc.knowledge_ids = [item["id"] for item in nodes]
    result = plan(doc, nodes, [])
    memberships = {item["knowledgeId"]: item for item in result["memberships"]}
    assert memberships["k-ff"]["role"] == ROLE_SHARED
    assert memberships["k-ff"]["reasonCodes"] == ["CONCEPT_NOT_A_TYPE"]
    assert not any(item["knowledgeId"] == "k-ff" for item in result["subjects"])


def test_single_member_namespace_is_reported_instead_of_invented():
    nodes = NODES + [
        node(
            "k-sync",
            "Collections.synchronizedMap",
            "java:java.util.collections.synchronizedmap",
            "Map",
        )
    ]
    doc = document()
    doc.knowledge_ids = [item["id"] for item in nodes]
    result = plan(doc, nodes, [])
    memberships = {item["knowledgeId"]: item for item in result["memberships"]}
    assert memberships["k-sync"]["role"] == ROLE_UNRESOLVED
    assert memberships["k-sync"]["reasonCodes"] == ["NAMESPACE_WITHOUT_CENTRE"]
    assert not any(
        item["subjectKey"] == "java:java.util.collections"
        for item in result["missingCoreSubjects"]
    )
    assert "AMBIGUOUS_NAMESPACE" in [item["code"] for item in result["conflicts"]]



def _domain_document(name, segments, nodes):
    return SimpleNamespace(
        id=f"doc-{name}",
        name=name,
        scope=name.removesuffix(".md"),
        segment_count=len(segments),
        segments=segments,
        knowledge_ids=[item["id"] for item in nodes],
    )


def _domain_anchors(domain, *, omit=()):
    import json
    from pathlib import Path

    policy_path = (
        Path(__file__).parents[1]
        / "app"
        / "learning_outline_policies"
        / f"{domain}.json"
    )
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    return [
        node(
            f"anchor-{index}",
            subject.get("anchorName") or subject["title"],
            subject["semanticKey"],
        )
        for index, subject in enumerate(policy["subjects"])
        if subject["semanticKey"] not in set(omit)
    ]


def test_mysql_domain_outline_routes_misclassified_members_to_their_real_subject():
    anchors = _domain_anchors("mysql", omit={"mysql:binlog"})
    details = [
        node("d-binlog", "binlog", "mysql:binlog", "数据库架构"),
        node("d-row-lock", "行锁", "mysql:row-lock", "存储引擎"),
        node("d-index", "非聚簇索引", "mysql:non-clustered-index", "存储引擎"),
        node("d-slow-log", "慢查询日志", "mysql:slow-query-log", "日志"),
    ]
    segments = [
        {"index": 0, "text": "## 数据库架构\n### binlog 写入在哪一层？"},
        {"index": 1, "text": "## 存储引擎\n### InnoDB 的行锁如何工作？\n### 什么是非聚簇索引？"},
        {"index": 2, "text": "## 日志\n### 慢查询日志怎么开启？"},
    ]
    doc = _domain_document("mysql.md", segments, anchors + details)
    result = plan(doc, anchors + details, [])
    homes = {item["knowledgeId"]: item["primaryUnitId"] for item in result["memberships"]}
    assert homes["d-binlog"] == "subject:mysql:binlog"
    assert any(section["subjectKey"] == "mysql:binlog" and section["sourceSegmentIndex"] == 0 for section in result["sections"])
    assert homes["d-row-lock"] == "subject:mysql:row_lock"
    assert homes["d-index"] == "subject:mysql:index"
    assert homes["d-slow-log"] == "subject:mysql:slow-sql"
    assert result["counts"]["missingCoreSubjects"] == 0
    assert result["counts"]["conflicts"] == 0
    assert len(homes) == len(anchors) + len(details)


def test_redis_outline_splits_pipeline_from_lua_and_groups_pubsub_aliases():
    anchors = _domain_anchors("redis")
    aliases = [node("alias-pubsub", "pub/sub 机制", "redis:pub_sub")]
    segments = [
        {"index": 0, "text": "## Redis 应用"},
        {"index": 1, "text": "### 为什么用 Pipeline？"},
        {"index": 2, "text": "### Redis Lua 脚本有什么用途？"},
    ]
    result = plan(_domain_document("redis.md", segments, anchors + aliases), anchors + aliases, [])
    homes = {item["knowledgeId"]: item["primaryUnitId"] for item in result["memberships"]}
    sources = {section["sourceSegmentIndex"]: section["subjectKey"] for section in result["sections"]}
    assert homes["alias-pubsub"] == "subject:redis:pub-sub"
    assert sources[1] == "redis:pipeline"
    assert sources[2] == "redis:lua"


def test_redis_domain_outline_does_not_promote_java_set_and_splits_application_questions():
    anchors = _domain_anchors("redis", omit={"redis:redis"})
    details = [
        node("d-set", "Set", "java:java.util.set", "待归类"),
        node("d-transaction-detail", "watch", "redis:watch", "Redis 应用"),
    ]
    segments = [
        {"index": 0, "text": "## 基础\n### Redis 有哪些数据类型？"},
        {"index": 1, "text": "## Redis应用\n### Redis事务如何实现？\n### Redis能实现分布式锁吗？\n### Redis如何实现消息队列？"},
        {"index": 2, "text": "## 高可用\n### Redis哨兵机制了解吗？"},
        {"index": 3, "text": "## 缓存设计\n### 什么是缓存击穿？\n### 如何保证缓存一致性？"},
    ]
    doc = _domain_document("redis.md", segments, anchors + details)
    result = plan(doc, anchors + details, [])
    subjects = {item["subjectKey"] for item in result["subjects"]}
    homes = {item["knowledgeId"]: item["primaryUnitId"] for item in result["memberships"]}
    assert "java:java.util.set" not in subjects
    assert homes["d-set"] == "subject:redis:redis"
    assert homes["d-transaction-detail"] == "subject:redis:multi"
    sections = {item["title"]: item["parentId"] for item in result["sections"]}
    assert sections["Redis事务如何实现？"] == "subject:redis:multi"
    assert sections["Redis能实现分布式锁吗？"] == "subject:redis:distributed-lock"
    assert sections["Redis如何实现消息队列？"] == "subject:middleware:message_queue"
    assert sections["Redis哨兵机制了解吗？"] == "subject:redis:sentinel"
    assert sections["什么是缓存击穿？"] == "subject:cache:breakdown"
    assert result["missingCoreSubjects"][0]["subjectKey"] == "redis:redis"
    assert result["missingCoreSubjects"][0]["displayName"] == "Redis"
    assert len(homes) == len(anchors) + len(details)
    assert result["counts"]["conflicts"] == 0
