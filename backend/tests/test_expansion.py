"""Layered semantic expansion from core concepts."""

from app.expansion import expand, pick_seeds, signature
from app.llm import ModelUnavailable

CONCEPTS = [
    {
        "name": "InnoDB",
        "summary": "支持事务的存储引擎",
        "importance": 0.9,
        "evidence": [
            {"segmentIndex": 1, "locator": "第 1 段", "quote": "InnoDB 支持事务"}
        ],
    },
    {
        "name": "MVCC",
        "summary": "多版本并发控制",
        "importance": 0.85,
        "evidence": [
            {"segmentIndex": 2, "locator": "第 2 段", "quote": "MVCC 实现一致性读"}
        ],
    },
    {
        "name": "临键锁",
        "summary": "记录锁与间隙锁的组合",
        "importance": 0.7,
        "evidence": [
            {"segmentIndex": 3, "locator": "第 3 段", "quote": "临键锁解决幻读"}
        ],
    },
    {
        "name": "死锁",
        "summary": "两个事务互相等待",
        "importance": 0.3,
        "evidence": [
            {"segmentIndex": 4, "locator": "第 4 段", "quote": "死锁需要回滚一个事务"}
        ],
    },
]


class Scripted:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0
        self.prompts: list[str] = []

    def complete_json(self, system, user):
        self.prompts.append(user)
        reply = self.replies[self.calls]
        self.calls += 1
        return reply


class Failing:
    def complete_json(self, system, user):
        raise ModelUnavailable("模型服务不可用")


def test_seeds_respect_threshold_and_fall_back():
    seeds = pick_seeds(CONCEPTS, seed_count=5, seed_importance=0.75)
    assert [item["name"] for item in seeds] == ["InnoDB", "MVCC"]
    fallback = pick_seeds(CONCEPTS, seed_count=2, seed_importance=0.99)
    assert [item["name"] for item in fallback] == ["InnoDB", "MVCC"]


def test_expansion_moves_outward_one_layer_at_a_time():
    replies = [
        {
            "relations": [
                {
                    "from": "InnoDB",
                    "to": "MVCC",
                    "type": "USES",
                    "explanation": "通过 MVCC 实现一致性读",
                },
                {
                    "from": "InnoDB",
                    "to": "死锁",
                    "type": "REQUIRES",
                    "explanation": "并发写入可能死锁",
                },
            ]
        },
        {
            "relations": [
                {
                    "from": "死锁",
                    "to": "临键锁",
                    "type": "USES",
                    "explanation": "临键锁可能引发死锁",
                }
            ]
        },
    ]
    model = Scripted(replies)
    result = expand(
        model,
        CONCEPTS,
        depth=2,
        seed_count=2,
        seed_importance=0.75,
        max_relations=10,
        existing=[],
    )
    assert [(item["from"], item["to"]) for item in result.relations] == [
        ("InnoDB", "MVCC"),
        ("InnoDB", "死锁"),
        ("死锁", "临键锁"),
    ]
    assert [item["level"] for item in result.relations] == [1, 1, 2]
    assert result.levels == 2
    assert model.calls == 2


def test_expansion_drops_invalid_proposals():
    replies = [
        {
            "relations": [
                {
                    "from": "临键锁",
                    "to": "死锁",
                    "type": "USES",
                    "explanation": "起点不在核心集合",
                },
                {
                    "from": "InnoDB",
                    "to": "不存在的概念",
                    "type": "USES",
                    "explanation": "端点未知",
                },
                {
                    "from": "InnoDB",
                    "to": "MVCC",
                    "type": "未知类型",
                    "explanation": "类型非法",
                },
                {
                    "from": "InnoDB",
                    "to": "InnoDB",
                    "type": "IS_A",
                    "explanation": "自环",
                },
            ]
        }
    ]
    result = expand(
        Scripted(replies),
        CONCEPTS,
        depth=1,
        seed_count=2,
        seed_importance=0.75,
        max_relations=10,
        existing=[],
    )
    assert result.relations == []


def test_expansion_does_not_repeat_known_relations():
    existing = [{"from": "InnoDB", "to": "MVCC", "type": "USES"}]
    replies = [
        {
            "relations": [
                {"from": "InnoDB", "to": "MVCC", "type": "USES", "explanation": "重复"}
            ]
        }
    ]
    result = expand(
        Scripted(replies),
        CONCEPTS,
        depth=1,
        seed_count=2,
        seed_importance=0.75,
        max_relations=10,
        existing=existing,
    )
    assert result.relations == []


def test_expansion_reports_error_without_raising():
    result = expand(
        Failing(),
        CONCEPTS,
        depth=2,
        seed_count=2,
        seed_importance=0.75,
        max_relations=10,
        existing=[],
    )
    assert result.relations == []
    assert result.error and "第 1 层" in result.error


def test_bridge_pass_connects_what_outward_expansion_missed():
    replies = [
        {
            "relations": [
                {
                    "from": "InnoDB",
                    "to": "MVCC",
                    "type": "USES",
                    "explanation": "一致性读",
                }
            ]
        },
        {
            "relations": [
                {
                    "from": "临键锁",
                    "to": "死锁",
                    "type": "CONTRASTS_WITH",
                    "explanation": "并发问题",
                }
            ]
        },
    ]
    result = expand(
        Scripted(replies),
        CONCEPTS,
        depth=1,
        seed_count=2,
        seed_importance=0.75,
        max_relations=10,
        existing=[],
    )
    assert len(result.relations) == 2
    bridge = result.relations[1]
    assert bridge["from"] == "临键锁" and bridge["to"] == "死锁"
    assert bridge.get("bridge") is True
    assert bridge["level"] == 1


def test_bridge_is_skipped_when_everything_is_connected():
    model = Scripted(
        [
            {
                "relations": [
                    {
                        "from": "InnoDB",
                        "to": "MVCC",
                        "type": "USES",
                        "explanation": "a",
                    },
                    {
                        "from": "InnoDB",
                        "to": "临键锁",
                        "type": "USES",
                        "explanation": "b",
                    },
                    {
                        "from": "InnoDB",
                        "to": "死锁",
                        "type": "REQUIRES",
                        "explanation": "c",
                    },
                ]
            }
        ]
    )
    result = expand(
        model,
        CONCEPTS,
        depth=1,
        seed_count=2,
        seed_importance=0.75,
        max_relations=10,
        existing=[],
    )
    assert len(result.relations) == 3
    assert model.calls == 1  # no bridge call needed


def test_contrasts_signature_is_symmetric():
    assert signature("A", "B", "CONTRASTS_WITH") == signature(
        "B", "A", "CONTRASTS_WITH"
    )
    assert signature("A", "B", "USES") != signature("B", "A", "USES")


def test_expansion_accepts_incoming_relations_to_seed_to_preserve_direction():
    math_concepts = [
        {
            "name": "连续",
            "semanticKey": "math:continuity",
            "summary": "函数极限等于函数值",
            "importance": 0.95,
            "evidence": [{"segmentIndex": 1, "locator": "第 1 行", "quote": "连续"}],
        },
        {
            "name": "介值定理",
            "semanticKey": "math:intermediate-value-theorem",
            "summary": "闭区间连续函数取遍中间值",
            "importance": 0.6,
            "evidence": [{"segmentIndex": 2, "locator": "第 2 行", "quote": "介值定理"}],
        },
        {
            "name": "零点定理",
            "semanticKey": "math:zero-point-theorem",
            "summary": "介值定理的特例",
            "importance": 0.5,
            "evidence": [{"segmentIndex": 3, "locator": "第 3 行", "quote": "零点定理"}],
        },
    ]
    replies = [
        {
            "relations": [
                {
                    "from": "介值定理",
                    "to": "连续",
                    "type": "REQUIRES",
                    "explanation": "介值定理以闭区间连续为前提",
                }
            ]
        },
        {
            "relations": [
                {
                    "from": "零点定理",
                    "to": "介值定理",
                    "type": "IS_A",
                    "explanation": "零点定理是介值定理的推论",
                }
            ]
        },
    ]
    result = expand(
        Scripted(replies),
        math_concepts,
        depth=2,
        seed_count=1,
        seed_importance=0.9,
        max_relations=10,
        existing=[],
        name="高等数学（上册）.md",
        scope="高等数学",
    )
    assert [(r["from"], r["type"], r["to"]) for r in result.relations] == [
        ("介值定理", "REQUIRES", "连续"),
        ("零点定理", "IS_A", "介值定理"),
    ]
    assert [r["level"] for r in result.relations] == [1, 2]
