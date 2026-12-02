"""Document body extraction for the ingestion pipeline.

One registry maps a lower-case suffix to a reader, so upload validation, the
worker and the frontend format list all derive from the same table. Every reader
returns ``(locator, text)`` sections: the locator is what lets a candidate keep
"原文及位置" instead of an unattributed paragraph.
"""

import codecs
import csv
import io
import json
import re
import zipfile
from pathlib import Path

from bs4 import BeautifulSoup
from charset_normalizer import from_bytes
from docx import Document as DocxDocument
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader
from striprtf.striprtf import rtf_to_text

MAX_CHARS = 300_000
MAX_ZIP_ENTRIES = 3_000
MAX_ZIP_UNCOMPRESSED = 80 * 1024 * 1024
MAX_PDF_PAGES = 500


class ExtractionError(ValueError):
    """Only explicitly authored, user-safe parser errors are exposed."""


class _Sections:
    """Collects sections and refuses to grow past the document budget."""

    def __init__(self) -> None:
        self.items: list[tuple[str, str]] = []
        self.characters = 0

    def add(self, locator: str, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        self.characters += len(cleaned)
        if self.characters > MAX_CHARS:
            raise ExtractionError("正文过长，请拆分文档后上传")
        self.items.append((locator, cleaned))


def decode_bytes(raw: bytes) -> str:
    """Decode a text file, preferring a UTF-8 result and then readable Chinese.

    Legacy GBK material is common in this knowledge base, so a candidate that
    actually decodes into Chinese characters wins over a Western single-byte
    guess that merely succeeds without raising.
    """
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig", errors="replace")
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    detected = from_bytes(raw[:262_144]).best()
    encodings: list[str] = []
    if detected and detected.encoding:
        encodings.append(detected.encoding)
    for fallback in ("gb18030", "big5"):
        if fallback not in encodings:
            encodings.append(fallback)
    decoded: list[str] = []
    for encoding in encodings:
        try:
            decoded.append(raw.decode(encoding))
        except (LookupError, UnicodeDecodeError):
            continue
    if not decoded:
        return raw.decode("utf-8", errors="replace")

    def chinese(text: str) -> int:
        return sum(1 for character in text if "\u4e00" <= character <= "\u9fff")

    return max(decoded, key=chinese)


def _blocks(text: str) -> list[tuple[str, str]]:
    """Split running text into paragraph blocks labelled by their first line."""
    items: list[tuple[str, str]] = []
    buffer: list[str] = []
    start = 1
    for number, line in enumerate(text.splitlines(), 1):
        if not buffer:
            start = number
        if line.strip():
            buffer.append(line)
            if len(buffer) >= 40:
                items.append((f"第 {start} 行", "\n".join(buffer)))
                buffer = []
        elif buffer:
            items.append((f"第 {start} 行", "\n".join(buffer)))
            buffer = []
    if buffer:
        items.append((f"第 {start} 行", "\n".join(buffer)))
    return items


def _read_pdf(path: Path) -> _Sections:
    sections = _Sections()
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ExtractionError("加密 PDF 暂不支持，请先解密")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ExtractionError(f"PDF 不能超过 {MAX_PDF_PAGES} 页")
    for index, page in enumerate(reader.pages, 1):
        sections.add(f"第 {index} 页", page.extract_text() or "")
    return sections


def _read_docx(path: Path) -> _Sections:
    sections = _Sections()
    document = DocxDocument(path)
    paragraph = 0
    for item in document.paragraphs:
        if item.text.strip():
            paragraph += 1
            sections.add(f"第 {paragraph} 段", item.text)
    for index, table in enumerate(document.tables, 1):
        rows = [
            " | ".join(cell.text.strip() for cell in row.cells) for row in table.rows
        ]
        sections.add(f"表格 {index}", "\n".join(row for row in rows if row.strip()))
    return sections


def _read_pptx(path: Path) -> _Sections:
    sections = _Sections()
    presentation = Presentation(path)
    for index, slide in enumerate(presentation.slides, 1):
        chunks: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                chunks.extend(
                    paragraph.text
                    for paragraph in shape.text_frame.paragraphs
                    if paragraph.text.strip()
                )
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    cells = " | ".join(cell.text.strip() for cell in row.cells)
                    if cells.strip(" |"):
                        chunks.append(cells)
        sections.add(f"第 {index} 页幻灯片", "\n".join(chunks))
    return sections


def _read_xlsx(path: Path) -> _Sections:
    sections = _Sections()
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            buffer: list[str] = []
            start = 0
            for number, row in enumerate(sheet.iter_rows(values_only=True), 1):
                cells = [str(value).strip() for value in row if value is not None]
                if not any(cells):
                    continue
                if not buffer:
                    start = number
                buffer.append(" | ".join(cells))
                if len(buffer) >= 40:
                    sections.add(
                        f"工作表 {sheet.title} 第 {start} 行", "\n".join(buffer)
                    )
                    buffer = []
            if buffer:
                sections.add(f"工作表 {sheet.title} 第 {start} 行", "\n".join(buffer))
    finally:
        workbook.close()
    return sections


def _read_delimited(path: Path, delimiter: str) -> _Sections:
    sections = _Sections()
    raw = path.read_bytes()
    reader = csv.reader(io.StringIO(decode_bytes(raw)), delimiter=delimiter)
    buffer: list[str] = []
    start = 0
    for number, row in enumerate(reader, 1):
        cells = [cell.strip() for cell in row]
        if not any(cells):
            continue
        if not buffer:
            start = number
        buffer.append(" | ".join(cells))
        if len(buffer) >= 40:
            sections.add(f"第 {start} 行", "\n".join(buffer))
            buffer = []
    if buffer:
        sections.add(f"第 {start} 行", "\n".join(buffer))
    return sections


def _read_csv(path: Path) -> _Sections:
    return _read_delimited(path, ",")


def _read_tsv(path: Path) -> _Sections:
    return _read_delimited(path, "\t")


def _read_json(path: Path) -> _Sections:
    sections = _Sections()
    try:
        payload = json.loads(decode_bytes(path.read_bytes()))
    except json.JSONDecodeError as exc:
        raise ExtractionError("JSON 格式无效，请检查文件内容") from exc
    lines: list[str] = []

    def walk(value, depth: int = 0) -> None:
        if depth > 12 or len(lines) > 20_000:
            return
        if isinstance(value, str):
            if value.strip():
                lines.append(value.strip())
        elif isinstance(value, dict):
            for key, item in value.items():
                if isinstance(item, (str, int, float, bool)) and str(item).strip():
                    lines.append(f"{key}: {item}")
                else:
                    walk(item, depth + 1)
        elif isinstance(value, list):
            for item in value:
                walk(item, depth + 1)

    walk(payload)
    sections.add("JSON 内容", "\n".join(lines))
    return sections


def _read_html(path: Path) -> _Sections:
    sections = _Sections()
    soup = BeautifulSoup(decode_bytes(path.read_bytes()), "lxml")
    for tag in soup(["script", "style", "noscript", "head"]):
        tag.decompose()
    for index, block in enumerate(
        soup.find_all(
            ["h1", "h2", "h3", "h4", "p", "li", "td", "th", "pre", "blockquote"]
        ),
        1,
    ):
        text = " ".join(block.get_text(" ", strip=True).split())
        sections.add(f"第 {index} 个段落", text)
    if not sections.items:
        sections.add("网页正文", " ".join(soup.get_text("\n", strip=True).split()))
    return sections


def _read_rtf(path: Path) -> _Sections:
    sections = _Sections()
    text = rtf_to_text(decode_bytes(path.read_bytes()), errors="ignore")
    for locator, block in _blocks(text):
        sections.add(locator, block)
    return sections


def _read_text(path: Path) -> _Sections:
    sections = _Sections()
    for locator, block in _blocks(decode_bytes(path.read_bytes())):
        sections.add(locator, block)
    return sections


def _read_markdown(path: Path) -> _Sections:
    """Drop YAML front matter, then keep the prose and code blocks as-is."""
    text = decode_bytes(path.read_bytes())
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if 0 < end < 4000:
            text = text[end + 4 :]
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    sections = _Sections()
    for locator, block in _blocks(text):
        sections.add(locator, block)
    return sections


READERS = {
    ".pdf": _read_pdf,
    ".docx": _read_docx,
    ".pptx": _read_pptx,
    ".xlsx": _read_xlsx,
    ".txt": _read_text,
    ".md": _read_markdown,
    ".markdown": _read_markdown,
    ".csv": _read_csv,
    ".tsv": _read_tsv,
    ".json": _read_json,
    ".html": _read_html,
    ".htm": _read_html,
    ".xml": _read_html,
    ".rtf": _read_rtf,
    ".log": _read_text,
    ".yaml": _read_text,
    ".yml": _read_text,
}

LABELS = {
    ".pdf": "PDF",
    ".docx": "DOCX",
    ".pptx": "PPTX",
    ".xlsx": "XLSX",
    ".txt": "纯文本",
    ".md": "Markdown",
    ".markdown": "Markdown",
    ".csv": "CSV",
    ".tsv": "TSV",
    ".json": "JSON",
    ".html": "HTML",
    ".htm": "HTML",
    ".xml": "XML",
    ".rtf": "RTF",
    ".log": "日志文本",
    ".yaml": "YAML",
    ".yml": "YAML",
}

SUPPORTED_SUFFIXES = frozenset(READERS)
CONTAINER_MARKERS = {
    ".docx": "word/document.xml",
    ".pptx": "ppt/presentation.xml",
    ".xlsx": "xl/workbook.xml",
}


def label_for(suffix: str) -> str:
    return LABELS.get(suffix, suffix.lstrip(".").upper())


def validate_container(path: Path, suffix: str) -> None:
    """Check the bytes really are the declared format before storing metadata."""
    if suffix == ".pdf":
        with path.open("rb") as stream:
            if not stream.read(1024).lstrip().startswith(b"%PDF-"):
                raise ExtractionError("文件内容不是有效的 PDF")
        return
    marker = CONTAINER_MARKERS.get(suffix)
    if not marker:
        return
    try:
        with zipfile.ZipFile(path) as archive:
            items = archive.infolist()
            if (
                len(items) > MAX_ZIP_ENTRIES
                or sum(item.file_size for item in items) > MAX_ZIP_UNCOMPRESSED
            ):
                raise ExtractionError("文档解压内容超过限制")
            names = archive.namelist()
            if marker not in names or "[Content_Types].xml" not in names:
                raise ExtractionError(f"文件内容不是有效的 {label_for(suffix)}")
    except zipfile.BadZipFile as exc:
        raise ExtractionError(f"{label_for(suffix)} 文件已损坏") from exc


def extract_text(path: Path) -> list[dict]:
    """Return numbered segments with locators; raises ExtractionError when empty."""
    suffix = path.suffix.lower()
    reader = READERS.get(suffix)
    if reader is None:
        raise ExtractionError(f"不支持的文档格式：{suffix}")
    if suffix in {
        ".txt",
        ".md",
        ".markdown",
        ".csv",
        ".tsv",
        ".json",
        ".log",
        ".yaml",
        ".yml",
    }:
        if path.stat().st_size == 0:
            raise ExtractionError("文件为空")
    sections = reader(path)
    segments: list[dict] = []
    for locator, text in sections.items:
        for start in range(0, len(text), 1500):
            segments.append(
                {
                    "index": len(segments) + 1,
                    "locator": locator,
                    "text": text[start : start + 1500],
                }
            )
            if len(segments) > 4000:
                raise ExtractionError("正文片段过多，请拆分文档后上传")
    if not segments:
        raise ExtractionError("未提取到文字正文，扫描件需要 OCR 后再上传")
    return segments
