"""Durable text-extraction queue. Does not pretend text extraction is graph ingestion."""

import logging
import threading
from datetime import timedelta
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader
from sqlalchemy import or_, select

from app.models import Document, ParseTask, utcnow

logger = logging.getLogger(__name__)


class ExtractionError(ValueError):
    """Only explicitly authored, user-safe parser errors are exposed."""


def extract_text(path: Path) -> list[dict]:
    sections = []
    if path.suffix == ".pdf":
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ExtractionError("加密 PDF 暂不支持，请先解密")
        if len(reader.pages) > 500:
            raise ExtractionError("PDF 不能超过 500 页")
        for index, page in enumerate(reader.pages):
            sections.append((f"第 {index + 1} 页", page.extract_text() or ""))
    else:
        document = DocxDocument(path)
        for index, paragraph in enumerate(document.paragraphs):
            sections.append((f"第 {index + 1} 段", paragraph.text))
        for index, table in enumerate(document.tables):
            sections.append(
                (
                    f"表格 {index + 1}",
                    "\n".join(
                        " | ".join(cell.text for cell in row.cells)
                        for row in table.rows
                    ),
                )
            )
    result, count = [], 0
    for locator, text in sections:
        text = text.strip()
        count += len(text)
        if count > 300000:
            raise ExtractionError("正文过长，请拆分文档后上传")
        for start in range(0, len(text), 1500):
            result.append(
                {
                    "index": len(result) + 1,
                    "locator": locator,
                    "text": text[start : start + 1500],
                }
            )
    if not result:
        raise ExtractionError("未提取到文字正文，扫描件需要 OCR 后再上传")
    return result


class TextWorker:
    def __init__(self, database, settings):
        self.database, self.settings = database, settings
        self.stop = threading.Event()
        self.thread = threading.Thread(
            target=self.run, name="document-worker", daemon=True
        )

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=10)

    def process_once(self) -> bool:
        now = utcnow()
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ParseTask)
                .where(
                    or_(
                        ParseTask.status == "QUEUED",
                        (ParseTask.status == "RUNNING") & (ParseTask.lease_until < now),
                    )
                )
                .order_by(ParseTask.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if not task:
                return False
            document = db.get(Document, task.document_id)
            if not document or document.deleted_at:
                task.status, task.finished_at = "CANCELLED", now
                db.commit()
                return True
            task_id, document_id = task.id, document.id
            if task.attempts >= 3:
                task.status, task.error, task.finished_at = (
                    "FAILED",
                    "任务执行多次中断，请手动重试",
                    now,
                )
                document.status, document.error, document.stage = (
                    "FAILED",
                    task.error,
                    "处理失败",
                )
                db.commit()
                return True
            task.status, task.attempts, task.lease_until = (
                "RUNNING",
                task.attempts + 1,
                now + timedelta(minutes=5),
            )
            claimed_attempt = task.attempts
            document.status, document.stage, document.progress = (
                "RUNNING",
                "提取文字正文",
                10,
            )
            key = document.object_key
            db.commit()
        error = None
        try:
            root = self.settings.upload_dir.resolve()
            path = (root / key).resolve()
            if path.parent != root:
                raise ExtractionError("文件路径异常")
            segments = extract_text(path)
        except ExtractionError as exc:
            error, segments = str(exc), []
        except Exception as exc:
            logger.warning(
                "document extraction failed task=%s type=%s",
                task_id,
                type(exc).__name__,
            )
            error, segments = "文件无法解析，请检查文件是否损坏", []
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ParseTask).where(ParseTask.id == task_id).with_for_update()
            )
            document = db.get(Document, document_id)
            # A stale worker must not overwrite a task claimed by another worker.
            if (
                task.status != "RUNNING"
                or task.attempts != claimed_attempt
                or task.lease_until <= utcnow()
            ):
                return True
            task.status, task.error, task.finished_at = (
                ("FAILED" if error else "SUCCEEDED"),
                error,
                utcnow(),
            )
            document.status = "FAILED" if error else "TEXT_READY"
            document.stage = "提取失败" if error else "正文已提取，待接入知识抽取"
            document.progress = 0 if error else 100
            document.error, document.segments, document.updated_at = (
                error,
                segments,
                utcnow(),
            )
            db.commit()
        return True

    def run(self):
        while not self.stop.is_set():
            try:
                if self.process_once():
                    continue
            except Exception as exc:
                logger.warning("worker unavailable: %s", type(exc).__name__)
            self.stop.wait(2)


if __name__ == "__main__":
    from app.config import get_settings
    from app.db.mysql import MySQLDatabase

    config = get_settings()
    database = MySQLDatabase(config)
    worker = TextWorker(database, config)
    try:
        worker.run()
    except KeyboardInterrupt:
        pass
    finally:
        database.close()
