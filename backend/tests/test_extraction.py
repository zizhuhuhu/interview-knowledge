"""Model output is only trusted after it is checked against the stored text."""

import pytest

from app.extraction import ExtractedKnowledge, normalise, select_segments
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
    assert concepts[0]["evidence"]["locator"] == "第 1 页"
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
    _, relations = normalise(raw, SEGMENTS, {}, 10)
    assert [(item["from"], item["to"], item["type"]) for item in relations] == [
        ("HashMap", "ConcurrentHashMap", "CONTRASTS_WITH")
    ]
    assert relations[0]["evidence"]["segmentIndex"] == 2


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


def test_prompt_budget_truncates_instead_of_overflowing():
    segments = [
        {"index": index, "locator": f"第 {index} 段", "text": "x" * 1000}
        for index in range(1, 40)
    ]
    chosen, truncated = select_segments(segments, 60, max_chars=5000)
    assert truncated and len(chosen) == 5
    assert ExtractedKnowledge().concepts == []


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
    assert body["max_tokens"] == 8192
    assert body["temperature"] == 0.1


def test_thinking_field_is_omitted_by_default():
    # Other OpenAI-compatible providers reject unknown parameters.
    assert "thinking" not in ChatModel(model_settings()).payload("system", "user")


def test_blank_content_is_retried_once(monkeypatch):
    model = ChatModel(model_settings())
    replies = iter(["   ", '{"concepts": []}'])
    monkeypatch.setattr(model, "_post", lambda body: next(replies))
    assert model.complete_json("system", "user") == {"concepts": []}
