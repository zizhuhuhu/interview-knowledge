"""Model output is only trusted after it is checked against the stored text."""

import pytest

from app.extraction import (
    ExtractedKnowledge,
    extract_all,
    merge,
    normalise,
    plan_chunks,
)
from app.llm import ChatModel, ModelOutputError, parse_json_object

SEGMENTS = [
    {
        "index": 1,
        "locator": "第 1 页",
        "text": "HashMap 基于哈希表实现，允许一个 null 键。",
    },
    {
        "index": 2,
        "locator": "第 2 页",
        "text": "ConcurrentHashMap 通过分段锁提升并发性能，读操作不加锁。",
    },
]


def test_parse_json_accepts_fences_and_prose():
    assert parse_json_object('{"concepts": []}') == {"concepts": []}
    assert parse_json_object('```json\n{"concepts": []}\n```') == {"concepts": []}
    assert parse_json_object('结果如下：{"concepts": []} 以上。') == {"concepts": []}
    with pytest.raises(ModelOutputError):
        parse_json_object("没有任何 JSON")


def test_parse_json_tolerates_raw_control_characters():
    # Models quote source text verbatim and often emit a bare newline inside a string.
    raw = '{"concepts":[{"name":"InnoDB","quote":"第一行\n第二行\t结束"}]}'
    parsed = parse_json_object(raw)
    assert parsed["concepts"][0]["quote"].endswith("结束")


def test_quotes_must_be_literal_and_names_must_appear():
    raw = {
        "concepts": [
            {
                "name": "HashMap",
                "aliases": "哈希表,不存在的别名",
                "semanticKey": "java:hashmap",
                "summary": "基于哈希表的映射实现",
                "quote": "HashMap 基于哈希表实现",
                "segment": 1,
            },
            {
                "name": "TreeMap",
                "summary": "红黑树实现",
                "quote": "TreeMap 使用红黑树",
                "segment": 1,
            },
            {
                "name": "ConcurrentHashMap",
                "summary": "并发映射",
                "quote": "并发哈希映射通过分段锁提升性能",
                "segment": 2,
            },
        ]
    }
    concepts, _ = normalise(raw, SEGMENTS, {}, 10)
    assert [item["name"] for item in concepts] == ["HashMap"]
    assert concepts[0]["evidence"][0]["locator"] == "第 1 页"
    assert concepts[0]["aliases"] == "哈希表"


def test_only_known_relation_types_and_endpoints_survive():
    raw = {
        "concepts": [
            {
                "name": "HashMap",
                "summary": "映射实现",
                "quote": "HashMap 基于哈希表实现",
                "segment": 1,
            },
            {
                "name": "ConcurrentHashMap",
                "summary": "并发映射",
                "quote": "ConcurrentHashMap 通过分段锁提升并发性能",
                "segment": 2,
            },
        ],
        "relations": [
            {
                "from": "HashMap",
                "to": "ConcurrentHashMap",
                "type": "CONTRASTS_WITH",
                "explanation": "两者并发语义不同",
                "quote": "HashMap 与 ConcurrentHashMap 的区别在于线程安全",
                "segment": 2,
            },
            {
                "from": "ConcurrentHashMap",
                "to": "HashMap",
                "type": "CONTRASTS_WITH",
                "explanation": "引文只说明一个对象的实现",
                "quote": "ConcurrentHashMap 通过分段锁提升并发性能",
                "segment": 2,
            },
            {
                "from": "HashMap",
                "to": "HashMap",
                "type": "IS_A",
                "explanation": "自环",
                "quote": "HashMap 基于哈希表实现",
                "segment": 1,
            },
            {
                "from": "HashMap",
                "to": "TreeMap",
                "type": "IS_A",
                "explanation": "类型不在允许集合",
                "quote": "HashMap 基于哈希表实现",
                "segment": 1,
            },
            {
                "from": "HashMap",
                "to": "Redis",
                "type": "USES",
                "explanation": "端点不在候选里",
                "quote": "HashMap 基于哈希表实现",
                "segment": 1,
            },
            {
                "from": "HashMap",
                "to": "ConcurrentHashMap",
                "type": "INVENTED",
                "explanation": "类型非法",
                "quote": "HashMap 基于哈希表实现",
                "segment": 1,
            },
        ],
    }
    segments = [SEGMENTS[0], {
        **SEGMENTS[1],
        "text": SEGMENTS[1]["text"] + "HashMap 与 ConcurrentHashMap 的区别在于线程安全。",
    }]
    _, relations = normalise(raw, segments, {}, 10)
    assert [(item["from"], item["to"], item["type"]) for item in relations] == [
        ("HashMap", "ConcurrentHashMap", "CONTRASTS_WITH")
    ]
    assert relations[0]["evidence"][0]["segmentIndex"] == 2


def test_existing_nodes_are_matched_and_allowed_as_endpoints():
    raw = {
        "concepts": [
            {
                "name": "ConcurrentHashMap",
                "summary": "并发映射",
                "quote": "ConcurrentHashMap 通过分段锁提升并发性能",
                "segment": 2,
            }
        ],
        "relations": [
            {
                "from": "ConcurrentHashMap",
                "to": "Java 集合框架",
                "type": "IS_A",
                "explanation": "属于集合框架",
                "quote": "ConcurrentHashMap 通过分段锁提升并发性能",
                "segment": 2,
            }
        ],
    }
    concepts, relations = normalise(raw, SEGMENTS, {"java 集合框架": "k-1"}, 10)
    assert concepts[0]["matchedId"] is None
    assert len(relations) == 1


def test_concept_with_semantic_key_does_not_match_an_unrelated_homonym():
    segments = [
        {"index": 1, "locator": "第 1 行", "text": "Redis Set 是无序且成员不重复的集合。"}
    ]
    raw = {"concepts": [
        {"name": "Set", "semanticKey": "redis:set", "quote": segments[0]["text"], "segment": 1}
    ]}
    concepts, _ = normalise(raw, segments, {"set": "java-node"}, 10)
    assert concepts[0]["matchedId"] is None
    concepts, _ = normalise(raw, segments, {"set": "java-node", "redis:set": "redis-node"}, 10)
    assert concepts[0]["matchedId"] == "redis-node"


def test_importance_is_clamped_and_defaults_to_zero():
    raw = {
        "concepts": [
            {
                "name": "HashMap",
                "summary": "映射实现",
                "quote": "HashMap 基于哈希表实现",
                "segment": 1,
                "importance": 0.82,
            },
            {
                "name": "ConcurrentHashMap",
                "summary": "并发映射",
                "quote": "ConcurrentHashMap 通过分段锁提升并发性能",
                "segment": 2,
                "importance": "1.5",
            },
            {
                "name": "null 键",
                "summary": "允许为空",
                "quote": "允许一个 null 键",
                "segment": 1,
                "importance": "很高的",
            },
        ]
    }
    concepts, _ = normalise(raw, SEGMENTS, {}, 10)
    scores = {item["name"]: item["importance"] for item in concepts}
    assert scores["HashMap"] == 0.82
    assert scores["ConcurrentHashMap"] == 1.0
    assert scores["null 键"] == 0.0


def test_relation_can_join_concepts_from_different_chunks():
    segments = [
        {"index": 1, "locator": "第 1 段", "text": "InnoDB 支持事务和行级锁。"},
        {"index": 2, "locator": "第 2 段", "text": "MVCC 通过 ReadView 实现一致性读。"},
        {"index": 3, "locator": "第 3 段", "text": "InnoDB 使用 MVCC 提升并发读性能。"},
    ]
    replies = [
        {
            "concepts": [
                {
                    "name": "InnoDB",
                    "summary": "存储引擎",
                    "quote": "InnoDB 支持事务和行级锁",
                    "segment": 1,
                    "importance": 0.9,
                }
            ],
            "relations": [],
        },
        {
            "concepts": [
                {
                    "name": "MVCC",
                    "summary": "多版本并发控制",
                    "quote": "MVCC 通过 ReadView 实现一致性读",
                    "segment": 2,
                    "importance": 0.8,
                }
            ],
            "relations": [],
        },
        {
            "concepts": [],
            "relations": [
                {
                    "from": "InnoDB",
                    "to": "MVCC",
                    "type": "USES",
                    "explanation": "InnoDB 使用 MVCC",
                    "quote": "InnoDB 使用 MVCC 提升并发读性能",
                    "segment": 3,
                }
            ],
        },
    ]
    result = extract_all(
        ScriptedModel(replies),
        "mysql",
        "MySQL",
        segments,
        None,
        max_segments=1,
        max_concepts=10,
        max_prompt_chars=100_000,
        max_chunks=10,
    )
    assert result.chunks == 3
    assert [item["name"] for item in result.concepts] == ["InnoDB", "MVCC"]
    assert len(result.relations) == 1
    assert result.relations[0]["evidence"][0]["locator"] == "第 3 段"


def test_chunks_cover_the_whole_document_within_budget():
    segments = [
        {"index": index, "locator": f"第 {index} 段", "text": "x" * 1000}
        for index in range(1, 40)
    ]
    chunks, covered = plan_chunks(
        segments, max_segments=60, max_chars=5000, max_chunks=20
    )
    assert [len(chunk) for chunk in chunks] == [5] * 7 + [4]
    assert covered == 39
    assert all(sum(len(item["text"]) for item in chunk) <= 5000 for chunk in chunks)


def test_chunk_cap_bounds_cost_and_reports_what_is_left():
    segments = [
        {"index": index, "locator": f"第 {index} 段", "text": "x" * 1000}
        for index in range(1, 40)
    ]
    chunks, covered = plan_chunks(
        segments, max_segments=5, max_chars=5000, max_chunks=2
    )
    assert len(chunks) == 2
    assert covered == 10 < len(segments)


def test_oversized_segment_still_gets_its_own_chunk():
    segments = [{"index": 1, "locator": "第 1 行", "text": "y" * 9000}]
    chunks, covered = plan_chunks(
        segments, max_segments=60, max_chars=5000, max_chunks=20
    )
    assert len(chunks) == 1 and covered == 1


def test_merge_keeps_one_concept_with_all_evidence():
    first = {
        "name": "HashMap",
        "summary": "哈希表实现",
        "aliases": "",
        "semanticKey": "java:hashmap",
        "topic": "集合",
        "evidence": [
            {"segmentIndex": 1, "locator": "第 1 页", "quote": "HashMap 基于哈希表实现"}
        ],
        "matchedId": None,
    }
    second = {
        "name": "hashmap",
        "summary": "",
        "aliases": "哈希表",
        "semanticKey": "",
        "topic": "",
        "evidence": [
            {"segmentIndex": 9, "locator": "第 9 页", "quote": "HashMap 允许 null 键"}
        ],
        "matchedId": None,
    }
    concepts, _ = merge([first, second], [])
    assert len(concepts) == 1
    assert len(concepts[0]["evidence"]) == 2
    assert concepts[0]["aliases"] == "哈希表"
    assert concepts[0]["summary"] == "哈希表实现"


def test_merge_deduplicates_relations_by_endpoints_and_type():
    relation = {
        "from": "HashMap",
        "to": "红黑树",
        "type": "USES",
        "explanation": "树化",
        "evidence": [{"segmentIndex": 1, "locator": "第 1 页", "quote": "转为红黑树"}],
    }
    relations, merged = merge([], [relation, dict(relation)])
    assert relations == [] and len(merged) == 1


def test_truncation_flag_reflects_coverage():
    knowledge = ExtractedKnowledge(covered_segments=10, total_segments=12)
    assert knowledge.truncated is True
    assert ExtractedKnowledge(covered_segments=12, total_segments=12).truncated is False


class ScriptedModel:
    """Returns one prepared reply per chunk, in order."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def complete_json(self, system, user):
        assert "正文片段" in user
        reply = self.replies[self.calls]
        self.calls += 1
        return reply


def model_settings(**overrides):
    from pydantic import SecretStr

    from app.config import Settings

    values = {
        "_env_file": None,
        "mysql_password": "test-only",
        "neo4j_password": "test-only-graph",
        "llm_base_url": "https://api.deepseek.com",
        "llm_api_key": SecretStr("test-key"),
        "llm_model": "deepseek-flash",
    }
    values.update(overrides)
    return Settings(**values)


def test_request_body_asks_for_json_without_thinking():
    body = ChatModel(model_settings(llm_thinking="disabled")).payload("system", "user")
    assert body["model"] == "deepseek-flash"
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert body["max_tokens"] == 16384
    assert body["temperature"] == 0.1


def test_thinking_field_is_omitted_by_default():
    # Other OpenAI-compatible providers reject unknown parameters.
    assert "thinking" not in ChatModel(model_settings()).payload("system", "user")


def test_blank_content_is_retried_once(monkeypatch):
    model = ChatModel(model_settings())
    replies = iter(["   ", '{"concepts": []}'])
    monkeypatch.setattr(model, "_post", lambda body: next(replies))
    assert model.complete_json("system", "user") == {"concepts": []}
