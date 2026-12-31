from app.extraction import extract_all
from app.outline import chapter_contexts, classify_concepts


def segments(*texts):
    return [
        {"index": i + 1, "locator": f"段 {i + 1}", "text": text}
        for i, text in enumerate(texts)
    ]


def test_outline_ignores_code_questions_and_intro():
    data = segments(
        "# MySQL",
        "## 前言",
        "## 索引",
        "### 1. B+树是什么？",
        "```sql\n## 假主题\n```",
        "## 事务",
        "### 2. MVCC是什么？",
    )
    topics, context = chapter_contexts(data)
    assert topics == ["索引", "事务"]
    assert context[4][-1]["path"] == ["索引", "1. B+树是什么？"]
    assert context[5][-1]["topic"] == "索引"


def test_small_headings_use_top_level_and_single_chapter_is_supported():
    assert chapter_contexts(segments("# 索引", "# 事务"))[0] == ["索引", "事务"]
    assert chapter_contexts(segments("# MySQL", "## 索引", "### B+树"))[0] == ["索引"]
    assert chapter_contexts(segments("HashMap 基于哈希表实现"))[0] == []


def test_quote_position_in_mixed_segment_and_no_unproven_assignment():
    data = segments("## 索引\nB+树有序存储数据。\n## 事务\nMVCC 保障并发事务读写。")
    concepts = [
        {
            "name": "MVCC",
            "topic": "事务实现原理",
            "evidence": [{"segmentIndex": 1, "quote": "MVCC 保障并发事务读写。"}],
        },
        {"name": "X", "topic": "虚构类别", "evidence": []},
    ]
    classify_concepts(concepts, data)
    assert concepts[0]["topic"] == "事务"
    assert concepts[0]["sectionPath"] == "事务"
    assert concepts[1]["topic"] == "待归类"


def test_named_section_outweighs_incidental_mention_and_is_idempotent():
    data = segments(
        "## 架构",
        "一次更新需要 redo log 记录。",
        "## 日志",
        "### redo log",
        "redo log 用于数据库崩溃恢复。",
    )
    concept = {
        "name": "redo log",
        "topic": "日志",
        "evidence": [
            {"segmentIndex": 2, "quote": "一次更新需要 redo log 记录。"},
            {"segmentIndex": 5, "quote": "redo log 用于数据库崩溃恢复。"},
        ],
    }
    classify_concepts([concept], data)
    assert concept["topic"] == "日志"
    assert concept["sectionPath"] == "日志 / redo log"
    classify_concepts([concept], data)
    assert concept["topic"] == "日志"


def test_every_chunk_gets_the_same_taxonomy_and_server_corrects_model_topic():
    data = segments(
        "## 索引", "B+树用于索引的有序存储。", "## 事务", "MVCC 保障并发事务的读写。"
    )

    class Model:
        def __init__(self):
            self.prompts = []

        def complete_json(self, system, prompt):
            self.prompts.append(prompt)
            name, index, quote = (
                ("B+树", 2, data[1]["text"])
                if len(self.prompts) == 1
                else ("MVCC", 4, data[3]["text"])
            )
            return {
                "concepts": [
                    {
                        "name": name,
                        "topic": "模型随意小分类",
                        "segment": index,
                        "quote": quote,
                    }
                ],
                "relations": [],
            }

    model = Model()
    result = extract_all(
        model,
        "资料",
        "MySQL",
        data,
        max_segments=2,
        max_concepts=10,
        max_prompt_chars=4000,
        max_chunks=5,
    )
    assert all("索引、事务" in prompt for prompt in model.prompts)
    assert {c["topic"] for c in result.concepts} == {"索引", "事务"}
    assert len(result.concepts) == 2


def test_non_markdown_pdf_skips_shell_comments_and_keeps_model_topics():
    pdf_segments = [
        {
            "index": 1,
            "locator": "第 1 页",
            "text": "Docker 面试题\nDocker 容器基于 Namespace 和 cgroups 实现隔离。",
        },
        {
            "index": 2,
            "locator": "第 2 页",
            "text": "# 第一阶段：构建\nFROM golang:1.21 AS builder\n# 第二阶段：运行\nFROM alpine:3.18",
        },
        {
            "index": 3,
            "locator": "第 3 页",
            "text": '# app 容器里可以直接通过 "redis:6379" 访问 redis\n# 如果镜像里没有 bash（比如 alpine 只有 sh）\ndocker exec -it app sh',
        },
    ]
    assert chapter_contexts(pdf_segments, "docker.pdf") == ([], {})
    # Even without filename, page locators identify non-Markdown sources.
    assert chapter_contexts(pdf_segments) == ([], {})

    concepts = [
        {
            "name": "Docker 容器",
            "topic": "核心原理",
            "evidence": [{"segmentIndex": 1, "quote": "Docker 容器基于 Namespace"}],
        },
        {
            "name": "docker exec",
            "topic": "常用命令",
            "evidence": [{"segmentIndex": 3, "quote": "docker exec -it app sh"}],
        },
    ]
    classify_concepts(concepts, pdf_segments, "docker.pdf")
    assert [c["topic"] for c in concepts] == ["核心原理", "常用命令"]


def test_comment_like_hash_lines_are_never_treated_as_chapters():
    data = segments(
        '# app 容器里可以直接通过 "redis:6379" 访问 redis',
        "# docker-compose.yml",
        "# 第二阶段：运行",
    )
    assert chapter_contexts(data)[0] == []

