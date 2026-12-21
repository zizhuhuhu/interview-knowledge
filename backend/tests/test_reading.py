from conftest import login

from app.models import Document, KnowledgeCandidate, utcnow
from app.source_reading import source_sections, split_afterword

MARKDOWN = """# Java 集合
## Set
### 30.讲讲 HashSet 的底层实现？
HashSet 由 HashMap 实现。

```java
// Keep blank lines and heading-looking text inside code.
# not a section

public boolean add(E e) { return map.put(e, PRESENT) == null; }
```

#### HashSet 如何去重
依据 hashCode 和 equals。

![流程](https://example.com/hashset.png)

### 31.TreeSet
下一题不应混入。
"""
SEGMENTS = [{"index": 1, "locator": "第 4 行", "text": "HashSet 由 HashMap 实现。"}]
EVIDENCE = [{"segmentIndex": 1, "quote": "HashSet 由 HashMap 实现。"}]


def test_reading_keeps_full_section_nested_explanations_code_images():
    result = source_sections("HashSet", SEGMENTS, EVIDENCE, MARKDOWN)
    assert len(result) == 1
    body = result[0]["body"]
    assert "hashCode 和 equals" in body
    assert "# not a section\n\npublic boolean" in body
    assert "https://example.com/hashset.png" in body
    assert "31.TreeSet" not in body
    assert result[0]["match"] == "section"


def test_heading_name_does_not_match_prefix_of_another_concept():
    result = source_sections("Hash", SEGMENTS, [], MARKDOWN)
    assert result == []


def test_afterword_is_folded_without_losing_text_or_matching_code():
    content = "```text\n说一点心里话。\n```\n\n技术正文。\n\n说一点心里话。\n作者附言。"
    body, afterword = split_afterword(content)
    assert "技术正文。" in body
    assert "说一点心里话。" in body  # The marker in a code fence is preserved.
    assert afterword == "说一点心里话。\n作者附言。"
    assert body + "\n\n" + afterword == content


def test_headingless_sources_return_explicit_context_and_merge_overlaps():
    segments = [
        {"index": i, "locator": f"第 {i} 页", "text": f"paragraph {i}"}
        for i in range(1, 9)
    ]
    result = source_sections(
        "HashSet", segments, [{"segmentIndex": 3}, {"segmentIndex": 4}]
    )
    assert len(result) == 1
    assert result[0]["match"] == "context"
    assert "paragraph 2" in result[0]["body"]
    assert "paragraph 6" in result[0]["body"]
    assert "paragraph 8" not in result[0]["body"]


def test_evidence_resolves_enclosing_question_without_named_heading():
    result = source_sections("PRESENT", SEGMENTS, EVIDENCE, MARKDOWN)
    assert len(result) == 1
    assert "30.讲讲 HashSet" in result[0]["heading"]


def test_extracted_line_number_cannot_redirect_equals_to_unrelated_section():
    source = "# 集合\n\n\n#### 什么是拉链法？\n\n使用链表处理哈希冲突。\n\n\n#### 怎么判断 key 相等呢？\n\n②、**equals()**：哈希码相同时，通过 equals() 比较两个 key。\n\n```java\nkey.equals(otherKey);\n```\n\n#### 扩容\n下一节。"
    # This extracted line deliberately points to the chaining heading in the raw file.
    segments = [
        {
            "index": 313,
            "locator": "第 4 行",
            "text": "②、**equals()**：哈希码相同时，通过 equals() 比较两个 key。",
        }
    ]
    evidence = [
        {"segmentIndex": 313, "quote": "哈希码相同时，通过 equals() 比较两个 key。"}
    ]
    result = source_sections("equals()", segments, evidence, source)
    assert len(result) == 1
    assert result[0]["heading"] == "怎么判断 key 相等呢？"
    assert "key.equals(otherKey)" in result[0]["body"]
    assert "拉链法" not in result[0]["body"]
    assert "下一节" not in result[0]["body"]


def test_quote_offset_resolves_subheading_inside_mixed_segment():
    source = "### 哈希冲突\n#### 拉链法\n链表处理。\n#### 键比较\n比较两个 key。\n"
    segments = [{"index": 1, "locator": "第 1 行", "text": source}]
    result = source_sections(
        "equals()", segments, [{"segmentIndex": 1, "quote": "比较两个 key。"}], source
    )
    assert result[0]["heading"] == "键比较"


def test_repeated_quote_uses_full_segment_and_normalized_whitespace():
    source = (
        "### 普通比较\n比较两个 key。\n### 目标比较\n先比较哈希码。\n\n比较两个 key。\n"
    )
    segments = [
        {"index": 1, "locator": "第 2 行", "text": "先比较哈希码。\n比较两个 key。"}
    ]
    result = source_sections(
        "equals()", segments, [{"segmentIndex": 1, "quote": "比较两个 key。"}], source
    )
    assert result[0]["heading"] == "目标比较"


def test_ambiguous_or_missing_source_match_returns_saved_context_instead_of_guess():
    source = "### 第一节\n相同的原文。\n### 第二节\n相同的原文。"
    segments = [{"index": 1, "locator": "第 2 行", "text": "相同的原文。"}]
    evidence = [{"segmentIndex": 1, "quote": "相同的原文。"}]
    result = source_sections("equals()", segments, evidence, source)
    assert result[0]["match"] == "context"
    assert result[0]["body"] == "相同的原文。"
    result = source_sections("equals()", segments, evidence, "### 已修改\n其他内容。")
    assert result[0]["match"] == "context"


class ReadingGraph:
    def get(self, label, resource_id):
        from app.errors import AppError

        if resource_id != "node-1":
            raise AppError(404, "NOT_FOUND", "未找到该记录")
        return {"id": resource_id, "name": "HashSet"}


def seed(db, settings):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    with db.session_factory() as session:
        for index, status in enumerate(["APPROVED", "APPROVED", "PENDING", "APPROVED"]):
            identifier = f"doc-{index}"
            (settings.upload_dir / f"{identifier}.md").write_text(
                MARKDOWN, encoding="utf-8"
            )
            session.add(
                Document(
                    id=identifier,
                    name=f"集合{index}.md",
                    original_name="collection.md",
                    object_key=f"{identifier}.md",
                    byte_size=100,
                    sha256="0" * 64,
                    uploaded_by="test-admin",
                    segments=SEGMENTS,
                    knowledge_ids=["node-1"],
                    deleted_at=utcnow() if index == 3 else None,
                )
            )
            session.add(
                KnowledgeCandidate(
                    id=f"candidate-{index}",
                    document_id=identifier,
                    kind="CONCEPT",
                    name="HashSet",
                    created_knowledge_id="node-1",
                    status=status,
                    evidence=EVIDENCE,
                )
            )
        session.commit()


def test_reading_requires_auth_and_supports_document_scope_pagination(api):
    client, db, settings = api
    client.app.state.graph = ReadingGraph()
    seed(db, settings)
    path = "/api/v1/admin/knowledge/node-1/reading"
    assert client.get(path).status_code == 401
    login(client)
    first = client.get(path, params={"pageSize": 1}).json()
    assert first["total"] == 2  # Excludes pending candidates and deleted docs.
    assert len(first["items"]) == 1
    second = client.get(path, params={"pageSize": 1, "page": 2}).json()
    assert second["items"][0]["documentId"] != first["items"][0]["documentId"]
    scoped = client.get(path, params={"documentId": "doc-1"}).json()
    assert scoped["total"] == 1
    assert scoped["items"][0]["documentId"] == "doc-1"
    assert "map.put" in scoped["items"][0]["body"]
    assert client.get(path, params={"documentId": "doc-3"}).json()["total"] == 0
    assert client.get("/api/v1/admin/knowledge/missing/reading").status_code == 404
    assert client.get(path, params={"pageSize": 11}).status_code == 422


def test_reading_viewer_is_forbidden(api):
    client, _, _ = api
    login(client, "viewer")
    assert client.get("/api/v1/admin/knowledge/node-1/reading").status_code == 403
