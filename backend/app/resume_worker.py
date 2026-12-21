"""Durable background worker for member resume parsing, redaction, and matching.

Strictly isolated from public document ingestion:
- reads only from the private ``resume`` object storage bucket
- runs local PII redaction before any LLM call
- writes structured results only to ``resume_analyses`` scoped by ``user_id``
- never creates or mutates public ``Knowledge`` nodes in Neo4j
"""

from __future__ import annotations

import logging
import threading
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import or_, select

from app.extractors import ExtractionError, extract_text
from app.models import ResumeAnalysis, ResumeParseTask, UserDocument, utcnow
from app.object_storage import materialized
from app.resume_extraction import extract_resume_structure
from app.resume_matching import (
    MATCHER_VERSION,
    catalog_signature,
    load_enriched_catalog,
    match_resume_knowledge,
)
from app.resume_redaction import redact_resume_segments

logger = logging.getLogger(__name__)


def enqueue_resume_parse(db, resume: UserDocument) -> ResumeParseTask:
    """Queue a resume parse task if one is not already active."""
    active = db.scalar(
        select(ResumeParseTask)
        .where(
            ResumeParseTask.resume_id == resume.id,
            ResumeParseTask.status.in_(("QUEUED", "RUNNING")),
        )
        .order_by(ResumeParseTask.created_at.desc())
        .limit(1)
    )
    if active is not None:
        return active

    task = ResumeParseTask(
        resume_id=resume.id,
        user_id=resume.user_id,
        status="QUEUED",
    )
    db.add(task)
    resume.parse_status = "QUEUED"
    resume.parse_stage = "等待解析"
    resume.parse_progress = 5
    resume.parse_error = None
    db.flush()
    return task


class ResumeParseWorker:
    def __init__(self, database, settings, graph=None, *, model=None):
        self.database = database
        self.settings = settings
        self.graph = graph
        self.model = model
        self.owner_id = f"resume-worker-{uuid4().hex[:8]}"
        self.stop = threading.Event()
        self.thread = threading.Thread(
            target=self.run, name="resume-parse-worker", daemon=True
        )

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.thread.join(timeout=10)

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                worked = self.process_once()
            except Exception as exc:
                logger.warning("resume worker loop error (%s)", type(exc).__name__)
                worked = False
            if not worked:
                self.stop.wait(1.0)

    def _update_progress(
        self,
        task_id: str,
        resume_id: str,
        claimed_attempt: int,
        *,
        stage: str,
        progress: int,
    ) -> bool:
        now = utcnow()
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ResumeParseTask)
                .where(ResumeParseTask.id == task_id)
                .with_for_update()
            )
            resume = db.get(UserDocument, resume_id)
            if (
                task is None
                or resume is None
                or resume.deleted_at is not None
                or task.status != "RUNNING"
                or task.attempts != claimed_attempt
            ):
                return False
            task.lease_until = now + timedelta(minutes=5)
            resume.parse_status = "RUNNING"
            resume.parse_stage = stage
            resume.parse_progress = progress
            db.commit()
            return True

    def _load_catalog_nodes(self) -> tuple[list[dict], str]:
        if self.graph is None:
            return [], ""
        with self.database.session_factory() as db:
            nodes = load_enriched_catalog(db, self.graph)
            sig = catalog_signature(db)
            return nodes, sig

    def process_once(self) -> bool:
        now = utcnow()
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ResumeParseTask)
                .where(
                    or_(
                        ResumeParseTask.status == "QUEUED",
                        (ResumeParseTask.status == "RUNNING")
                        & (ResumeParseTask.lease_until < now),
                    )
                )
                .order_by(ResumeParseTask.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if task is None:
                return False

            resume = db.get(UserDocument, task.resume_id)
            if resume is None or resume.deleted_at is not None or resume.status == "DELETE_PENDING":
                task.status = "CANCELLED"
                task.finished_at = now
                db.commit()
                return True

            task_id = task.id
            resume_id = resume.id
            user_id = resume.user_id
            object_key = resume.object_key
            storage_backend = resume.storage_backend
            source_sha256 = resume.sha256

            if task.attempts >= 3:
                message = "简历解析多次中断，请重新发起解析"
                task.status = "FAILED"
                task.error = message
                task.finished_at = now
                resume.parse_status = "FAILED"
                resume.parse_stage = "解析失败"
                resume.parse_progress = 0
                resume.parse_error = message
                db.commit()
                return True

            task.status = "RUNNING"
            task.attempts += 1
            task.lease_owner = self.owner_id
            task.lease_until = now + timedelta(minutes=5)
            claimed_attempt = task.attempts
            resume.parse_status = "RUNNING"
            resume.parse_stage = "提取并脱敏正文"
            resume.parse_progress = 15
            resume.parse_error = None
            db.commit()

        error: str | None = None
        redacted = None
        extracted = None
        matched = None

        try:
            with materialized(self.settings, "resume", object_key, storage_backend) as path:
                raw_segments = extract_text(path)
            redacted = redact_resume_segments(raw_segments)

            if not self._update_progress(
                task_id,
                resume_id,
                claimed_attempt,
                stage="识别技术点与项目结构",
                progress=50,
            ):
                return True

            catalog_nodes, cat_sig = self._load_catalog_nodes()
            extracted = extract_resume_structure(
                redacted.segments,
                self.settings,
                catalog_nodes=catalog_nodes,
                model=self.model,
            )

            if not self._update_progress(
                task_id,
                resume_id,
                claimed_attempt,
                stage="匹配公共知识库",
                progress=80,
            ):
                return True

            matched = match_resume_knowledge(extracted.tech_points, catalog_nodes)
            if cat_sig:
                redacted.summary["catalogSignature"] = cat_sig
                redacted.summary["matcherVersion"] = MATCHER_VERSION
        except ExtractionError as exc:
            error = str(exc)
        except Exception as exc:
            logger.warning(
                "resume parsing failed task=%s type=%s", task_id, type(exc).__name__
            )
            error = "简历解析失败，请确认文件完整后重试"

        finished_at = utcnow()
        with self.database.session_factory() as db:
            task = db.scalar(
                select(ResumeParseTask)
                .where(ResumeParseTask.id == task_id)
                .with_for_update()
            )
            resume = db.get(UserDocument, resume_id)
            if (
                task is None
                or resume is None
                or resume.deleted_at is not None
                or task.status != "RUNNING"
                or task.attempts != claimed_attempt
            ):
                return True

            if error is not None or redacted is None or extracted is None or matched is None:
                task.status = "FAILED"
                task.error = error or "简历解析失败"
                task.finished_at = finished_at
                resume.parse_status = "FAILED"
                resume.parse_stage = "解析失败"
                resume.parse_progress = 0
                resume.parse_error = task.error
                db.commit()
                return True

            existing = db.scalar(
                select(ResumeAnalysis)
                .where(ResumeAnalysis.resume_id == resume_id)
                .with_for_update()
            )
            if existing is None:
                analysis = ResumeAnalysis(
                    resume_id=resume_id,
                    user_id=user_id,
                    version=1,
                    source_sha256=source_sha256,
                    redacted_segments=redacted.segments,
                    redaction_summary=redacted.summary,
                    structured_profile=extracted.structured_profile,
                    extracted_skills=matched.skills,
                    matched_knowledge_ids=matched.matched_knowledge_ids,
                    unmatched_skills=matched.unmatched_skills,
                    extraction_mode=extracted.extraction_mode,
                    model_name=extracted.model_name,
                    created_at=finished_at,
                    updated_at=finished_at,
                )
                db.add(analysis)
            else:
                existing.version += 1
                existing.source_sha256 = source_sha256
                existing.redacted_segments = redacted.segments
                existing.redaction_summary = redacted.summary
                existing.structured_profile = extracted.structured_profile
                existing.extracted_skills = matched.skills
                existing.matched_knowledge_ids = matched.matched_knowledge_ids
                existing.unmatched_skills = matched.unmatched_skills
                existing.extraction_mode = extracted.extraction_mode
                existing.model_name = extracted.model_name
                existing.updated_at = finished_at

            task.status = "SUCCEEDED"
            task.error = None
            task.finished_at = finished_at
            resume.parse_status = "PARSED"
            resume.parse_stage = "解析完成"
            resume.parse_progress = 100
            resume.parse_error = None
            resume.parsed_at = finished_at
            db.commit()
            return True
