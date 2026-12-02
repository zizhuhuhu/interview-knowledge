"""Format coverage for ingestion: every registered reader must yield segments."""

from io import BytesIO

import pytest
from docx import Document as DocxDocument
from openpyxl import Workbook
from pptx import Presentation

from app.extractors import (
    SUPPORTED_SUFFIXES,
    ExtractionError,
    extract_text,
    label_for,
    validate_container,
)
from conftest import login


def write(tmp_path, name: str, content: bytes):
    path = tmp_path / name
    path.write_bytes(content)
    return path


def text_of(path):
    return "\n".join(segment["text"] for segment in extract_text(path))


def test_plain_text_and_markdown_strip_front_matter(tmp_path):
    plain = write(tmp_path, "notes.txt", "集合框架\n\nHashMap 基于哈希表。".encode())
    segments = extract_text(plain)
    assert any("HashMap" in item["text"] for item in segments)
    assert segments[0]["locator"].startswith("第 ")

    markdown = write(
        tmp_path,
        "notes.md",
        "---\ntitle: 内参\n---\n\n## 并发\n\nsynchronized 是可重入锁。".encode(),
    )
    body = text_of(markdown)
    assert "synchronized" in body
    assert "title: 内参" not in body


def test_gb18030_text_is_detected(tmp_path):
    path = write(tmp_path, "legacy.txt", "数据库索引使用 B+ 树。".encode("gb18030"))
    assert "B+ 树" in text_of(path)


def test_structured_text_formats(tmp_path):
    csv_path = write(tmp_path, "scores.csv", "知识点,权重\nHashMap,3\n".encode())
    assert "HashMap | 3" in text_of(csv_path)

    json_path = write(
        tmp_path, "data.json", '{"topic":"JVM","detail":{"gc":"分代回收"}}'.encode()
    )
    body = text_of(json_path)
    assert "JVM" in body and "分代回收" in body

    html_path = write(
        tmp_path,
        "page.html",
        "<html><head><script>bad()</script></head><body><h1>Redis</h1>"
        "<p>持久化方式</p></body></html>".encode(),
    )
    body = text_of(html_path)
    assert "Redis" in body and "持久化方式" in body and "bad()" not in body

    rtf_path = write(
        tmp_path,
        "note.rtf",
        r"{\rtf1\ansi\deff0 {\fonttbl}\f0 Java \'bc\'af\'c8\'ba.}".encode(),
    )
    assert extract_text(rtf_path)


def test_office_containers(tmp_path):
    document = DocxDocument()
    document.add_paragraph("线程池参数")
    buffer = BytesIO()
    document.save(buffer)
    assert "线程池参数" in text_of(write(tmp_path, "a.docx", buffer.getvalue()))

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "索引"
    sheet.append(["类型", "说明"])
    sheet.append(["B+ 树", "范围查询友好"])
    buffer = BytesIO()
    workbook.save(buffer)
    xlsx = write(tmp_path, "a.xlsx", buffer.getvalue())
    assert "B+ 树 | 范围查询友好" in text_of(xlsx)

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "缓存穿透"
    buffer = BytesIO()
    presentation.save(buffer)
    assert "缓存穿透" in text_of(write(tmp_path, "a.pptx", buffer.getvalue()))


def test_container_checks_reject_disguised_files(tmp_path):
    fake_docx = write(tmp_path, "fake.docx", b"not a zip")
    with pytest.raises(ExtractionError):
        validate_container(fake_docx, ".docx")

    fake_pdf = write(tmp_path, "fake.pdf", b"not a pdf")
    with pytest.raises(ExtractionError):
        validate_container(fake_pdf, ".pdf")

    empty = write(tmp_path, "empty.txt", b"")
    with pytest.raises(ExtractionError):
        extract_text(empty)


def test_registry_lists_the_supported_formats():
    for suffix in (".txt", ".md", ".csv", ".json", ".html", ".rtf", ".xlsx", ".pptx"):
        assert suffix in SUPPORTED_SUFFIXES
    assert label_for(".md") == "Markdown"


def test_upload_accepts_markdown_and_rejects_unknown(api, tmp_path):
    client, db, settings = api
    headers = login(client)
    response = client.post(
        "/api/v1/admin/documents",
        files={"file": ("notes.md", "## 并发\n\nAQS 是同步器基础。".encode())},
        data={"name": "并发笔记"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["type"] == "Markdown"
    assert body["status"] == "QUEUED"

    assert (
        client.post(
            "/api/v1/admin/documents",
            files={"file": ("tool.exe", b"MZ")},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/admin/documents",
            files={"file": ("old.doc", b"\xd0\xcf\x11\xe0")},
            headers=headers,
        ).status_code
        == 422
    )
