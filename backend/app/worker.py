"""Durable document queue: body extraction, model extraction, then graph ingestion.

Text extraction and knowledge extraction are separate tasks because they fail for
different reasons and cost different amounts. Validated model candidates are
automatically written to the public graph after extraction.
"""

import logging
import threading
from datetime import timedelta

from sqlalchemy import or_, select

from app.expansion import expand, store_expansion
from app.extraction import extract_all, store_candidates
from app.extractors import ExtractionError, extract_text
from app.llm import ChatModel, ModelOutputError, ModelUnavailable
from app.models import Document, ParseTask, utcnow
from app.object_storage import materialized
from app.review import auto_approve_pending
from app.tasks import enqueue

logger = logging.getLogger(__name__)


class TaskLost(Exception):
    """Another worker owns the task now; stop without writing."""


class TextWorker:
    def __init__(self, database, settings, graph=None):
        self.database, self.settings = database, settings
        self.graph = graph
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
            task_id, document_id, kind = task.id, task.document_id, task.kind
            if task.attempts >= 3:
                message = (
                    "任务执行多次中断，请手动重试"
                    if kind == "TEXT"
                    else "模型抽取多次中断，请手动重试"
                )
                task.status, task.error, task.finished_at = "FAILED", message, now
                if kind == "TEXT":
                    document.status, document.error, document.stage = (
                        "FAILED",
                        message,
                        "处理失败",
                    )
                else:
                    document.extraction_status, document.extraction_error = (
                        "FAILED",
                        message,
                    )
                    document.stage = "知识抽取失败"
                db.commit()
                return True
            task.status, task.attempts, task.lease_until = (
                "RUNNING",
                task.attempts + 1,
                now + timedelta(minutes=5),
            )
            claimed_attempt = task.attempts
            if kind == "TEXT":
                document.status, document.stage, document.progress = (
                    "RUNNING",
                    "提取文字正文",
                    10,
                )
            else:
                document.extraction_status = "RUNNING"
                document.stage = "识别技术概念"
            db.commit()

        if kind == "EXTRACT":
            return self._extract(task_id, document_id, claimed_attempt)
        return self._read(task_id, document_id, claimed_attempt)

    def _read(self, task_id: str, document_id: str, claimed_attempt: int) -> bool:
        with self.database.session_factory() as db:
            document = db.get(Document, document_id)
            key = document.object_key if document else ""
            storage = document.storage_backend if document else "local"
        error, segments = None, []
        try:
            with materialized(self.settings, "knowledge", key, storage) as path:
                segments = extract_text(path)
        except ExtractionError as exc:
            error = str(exc)
        except Exception as exc:
            logger.warning(
                "document extraction failed task=%s type=%s",
                task_id,
                type(exc).__name__,
            )
            error = "文件无法解析，请检查文件是否损坏"
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ParseTask).where(ParseTask.id == task_id).with_for_update()
            )
            document = db.get(Document, document_id)
            if (
                task is None
                or task.status != "RUNNING"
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
            document.stage = "提取失败" if error else "正文已提取"
            document.progress = 0 if error else 100
            document.error, document.segments, document.updated_at = (
                error,
                segments,
                utcnow(),
            )
            document.segment_count = len(segments)
            if error:
                document.extraction_status = "NOT_RUN"
            elif self.settings.llm_configured:
                enqueue(db, document, "EXTRACT")
                document.stage = "正文已提取，等待知识抽取"
            else:
                document.stage = "正文已提取，未配置模型服务"
                document.extraction_status = "UNAVAILABLE"
            db.commit()
        return True

    def _extract(self, task_id: str, document_id: str, claimed_attempt: int) -> bool:
        with self.database.session_factory() as db:
            document = db.get(Document, document_id)
            if not document or not document.segments:
                return self._finish_extraction(
                    task_id,
                    document_id,
                    claimed_attempt,
                    "正文尚未就绪，请先完成正文提取",
                )
            document.extraction_status = "RUNNING"
            document.extraction_progress = 0
            document.processed_segments = 0
            db.commit()
            segments = list(document.segments)
            name, scope = document.name, document.scope

        match = self.graph.match_knowledge if self.graph else None
        try:
            result = extract_all(
                ChatModel(self.settings),
                name,
                scope,
                segments,
                match,
                max_segments=self.settings.llm_max_segments,
                max_concepts=self.settings.llm_max_concepts,
                max_prompt_chars=self.settings.llm_max_prompt_chars,
                max_chunks=self.settings.llm_max_chunks,
                on_chunk=lambda number, total, covered: self._on_chunk(
                    task_id, document_id, claimed_attempt, number, total, covered
                ),
            )
        except TaskLost:
            return True
        except (ModelUnavailable, ModelOutputError) as exc:
            return self._finish_extraction(
                task_id, document_id, claimed_attempt, str(exc)
            )
        except Exception as exc:
            logger.warning(
                "model extraction failed task=%s type=%s", task_id, type(exc).__name__
            )
            return self._finish_extraction(
                task_id, document_id, claimed_attempt, "模型抽取失败，请稍后重试"
            )

        expansion = None
        expansion_error = ""
        if self.settings.llm_expansion_enabled and result.concepts and not result.error:
            try:
                expansion = expand(
                    ChatModel(self.settings),
                    result.concepts,
                    depth=self.settings.llm_expansion_depth,
                    seed_count=self.settings.llm_expansion_seeds,
                    seed_importance=self.settings.llm_expansion_seed_importance,
                    max_relations=self.settings.llm_expansion_max_relations,
                    existing=result.relations,
                    on_level=lambda level, total: self._on_expansion_level(
                        task_id, document_id, claimed_attempt, level, total
                    ),
                    name=name,
                    scope=scope,
                )
            except TaskLost:
                return True
            except (ModelUnavailable, ModelOutputError) as exc:
                expansion_error = f"；扩展未完成：{exc}"
            except Exception as exc:
                logger.warning(
                    "expansion failed task=%s type=%s", task_id, type(exc).__name__
                )
                expansion_error = "；扩展未完成"

        with self.database.session_factory() as db:
            task = db.scalar(
                select(ParseTask).where(ParseTask.id == task_id).with_for_update()
            )
            document = db.get(Document, document_id)
            if (
                task is None
                or task.status != "RUNNING"
                or task.attempts != claimed_attempt
                or task.lease_until <= utcnow()
            ):
                return True
            concepts, relations = store_candidates(db, document, result)
            expanded = (
                store_expansion(db, document, expansion.relations)
                if expansion and expansion.relations
                else 0
            )
            # Persist the model output first. Each graph write is then committed
            # independently, so one invalid relation cannot discard valid nodes.
            db.commit()
            if self.graph is None:
                raise RuntimeError("automatic graph ingestion requires GraphRepository")
            learning_schema = (
                self.settings.learning_schema
                if self.settings.learning_enabled
                and self.settings.learning_generation_enabled
                else None
            )
            auto_approved, auto_skipped = auto_approve_pending(
                db,
                self.graph,
                document,
                actor_id=document.uploaded_by,
                learning_schema=learning_schema,
            )
            coverage = (
                f"，仅处理前 {result.covered_segments}/{result.total_segments} 段"
                if result.truncated
                else f"，共 {result.chunks} 块"
            )
            expansion_note = f" · 扩展 {expanded}" if expanded else ""
            skipped_note = f" · 跳过 {auto_skipped}" if auto_skipped else ""
            if expansion and expansion.error:
                expansion_note += f"（{expansion.error}）"
            elif expansion_error:
                expansion_note += expansion_error
            if result.error:
                task.status, task.error, task.finished_at = (
                    "FAILED",
                    result.error,
                    utcnow(),
                )
                document.extraction_status = "FAILED"
                document.extraction_error = result.error
                document.extraction_progress = int(
                    result.covered_segments * 100 / max(result.total_segments, 1)
                )
                document.stage = (
                    f"部分完成（自动入库 {auto_approved}{skipped_note}；"
                    f"知识 {concepts} · 关系 {relations}{coverage}）"
                )
            else:
                task.status, task.finished_at = "SUCCEEDED", utcnow()
                document.stage = (
                    f"已自动入库（知识 {concepts} · 关系 {relations}"
                    f"{expansion_note}{skipped_note}{coverage}）"
                )
            document.updated_at = utcnow()
            db.commit()
        return True

    def _on_chunk(
        self,
        task_id: str,
        document_id: str,
        claimed_attempt: int,
        number: int,
        total: int,
        covered: int,
    ) -> None:
        """Publish progress and renew the lease between chunks.

        Chunked extraction can outlive the 5 minute lease on a large document, so
        the lease is extended at every boundary and a stolen task aborts at once.
        """
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ParseTask).where(ParseTask.id == task_id).with_for_update()
            )
            document = db.get(Document, document_id)
            if (
                task is None
                or task.status != "RUNNING"
                or task.attempts != claimed_attempt
            ):
                raise TaskLost()
            task.lease_until = utcnow() + timedelta(minutes=5)
            if document is not None:
                document.extraction_progress = int(number * 85 / total)
                document.processed_segments = covered
                document.stage = f"识别技术概念（第 {number}/{total} 块）"
            db.commit()

    def _on_expansion_level(
        self,
        task_id: str,
        document_id: str,
        claimed_attempt: int,
        level: int,
        total: int,
    ) -> None:
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ParseTask).where(ParseTask.id == task_id).with_for_update()
            )
            document = db.get(Document, document_id)
            if (
                task is None
                or task.status != "RUNNING"
                or task.attempts != claimed_attempt
            ):
                raise TaskLost()
            task.lease_until = utcnow() + timedelta(minutes=5)
            if document is not None:
                document.extraction_progress = min(99, 85 + level * 7)
                document.stage = f"从核心概念扩展（第 {level} 层，已 {total} 条）"
            db.commit()

    def _finish_extraction(
        self, task_id: str, document_id: str, claimed_attempt: int, error: str
    ) -> bool:
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ParseTask).where(ParseTask.id == task_id).with_for_update()
            )
            document = db.get(Document, document_id)
            if (
                task is None
                or task.status != "RUNNING"
                or task.attempts != claimed_attempt
                or task.lease_until <= utcnow()
            ):
                return True
            task.status, task.error, task.finished_at = "FAILED", error, utcnow()
            document.extraction_status = "FAILED"
            document.extraction_error = error
            document.stage = "知识抽取失败"
            document.updated_at = utcnow()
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
    from app.db.neo4j import Neo4jDatabase
    from app.graph import GraphRepository

    config = get_settings()
    database = MySQLDatabase(config)
    neo4j = Neo4jDatabase(config)
    worker = TextWorker(database, config, GraphRepository(neo4j))
    try:
        worker.run()
    except KeyboardInterrupt:
        pass
    finally:
        neo4j.close()
        database.close()
