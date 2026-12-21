"""Background worker for learning generation (P1 skeleton).

The generator is injected so tests run deterministically and the real model can
be wired in without touching queue or publication rules.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import timedelta
from typing import Protocol

from sqlalchemy.orm import Session

from app.errors import AppError
from app.learning_schemas import LearningPayload
from app.learning_store import LEASE_SECONDS, MAX_ATTEMPTS, claim, fail, publish
from app.learning_v2 import LearningPayloadV2
from app.models import LearningJob, utcnow

logger = logging.getLogger(__name__)


class LearningGenerator(Protocol):
    def generate(
        self, knowledge: dict, *, document_id: str | None, technology_version: str
    ) -> LearningPayload | LearningPayloadV2: ...


class LearningWorker:
    def __init__(
        self,
        database,
        settings,
        graph,
        generator: LearningGenerator,
        *,
        generator_factory=None,
    ):
        self.database = database
        self.settings = settings
        self.graph = graph
        self.generator = generator
        self.generator_factory = generator_factory
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        if self._thread is not None:
            return
        count = (
            int(getattr(self.settings, "learning_concurrency", 3))
            if self.generator_factory
            else 1
        )
        # Generators hold mutable counters/reports. Never share them across lanes.
        for index in range(count):
            generator = (
                self.generator_factory() if self.generator_factory else self.generator
            )
            owner = f"learning-{uuid.uuid4().hex[:12]}-{index}"
            thread = threading.Thread(
                target=self._loop, args=(owner, generator), name=owner, daemon=True
            )
            self._threads.append(thread)
            thread.start()
        self._thread = self._threads[0]

    def close(self) -> None:
        self._stop.set()
        deadline = time.monotonic() + 5
        for thread in self._threads:
            thread.join(timeout=max(0, deadline - time.monotonic()))
        self._threads.clear()
        self._thread = None

    def _loop(self, owner: str, generator: LearningGenerator) -> None:
        interval = float(getattr(self.settings, "learning_poll_seconds", 2.0))
        while not self._stop.is_set():
            try:
                worked = self.process_once(owner, generator=generator)
            except Exception:
                logger.exception("learning worker iteration failed")
                worked = False
            if not worked:
                self._stop.wait(interval)

    def process_once(self, owner: str = "learning-worker", *, generator=None) -> bool:
        """Claim and finish at most one job. Returns True when work was done."""

        with self.database.session_factory() as session:
            job = claim(
                session,
                owner,
                lease_seconds=getattr(
                    self.settings, "learning_lease_seconds", LEASE_SECONDS
                ),
                attempts=getattr(self.settings, "learning_max_attempts", MAX_ATTEMPTS),
            )
            if job is None:
                session.commit()
                return False
            session.commit()
            heartbeat_stop = threading.Event()
            heartbeat = threading.Thread(
                target=self._heartbeat,
                args=(job.id, owner, heartbeat_stop),
                daemon=True,
            )
            heartbeat.start()
            try:
                return self._run(session, job, owner, generator or self.generator)
            finally:
                heartbeat_stop.set()
                heartbeat.join(timeout=4)

    def _heartbeat(self, job_id: str, owner: str, stop: threading.Event) -> None:
        from sqlalchemy import update

        lease = getattr(self.settings, "learning_lease_seconds", LEASE_SECONDS)
        while not stop.wait(max(1, lease / 3)):
            try:
                with self.database.session_factory() as session:
                    result = session.execute(
                        update(LearningJob)
                        .where(
                            LearningJob.id == job_id,
                            LearningJob.status == "RUNNING",
                            LearningJob.lease_owner == owner,
                        )
                        .values(lease_until=utcnow() + timedelta(seconds=lease))
                    )
                    session.commit()
                    if not result.rowcount:
                        return
            except Exception:
                logger.exception("learning job heartbeat failed")

    def _run(
        self, session: Session, job: LearningJob, owner: str, generator=None
    ) -> bool:
        generator = generator or self.generator
        started = time.monotonic()
        job_id = job.id
        try:
            try:
                knowledge = self.graph.get(
                    "Knowledge", self._knowledge_id(session, job)
                )
            except AppError as error:
                if error.status != 404:
                    raise
                knowledge = None
            if not knowledge:
                fail(
                    session,
                    job,
                    "KNOWLEDGE_MISSING",
                    "中心知识不存在或已被删除",
                    retry=False,
                )
                session.commit()
                return True
            payload = generator.generate(
                knowledge,
                document_id=self._document_id(session, job),
                technology_version=self._technology_version(session, job),
            )
            if isinstance(payload, dict):
                from app.learning_payloads import parse

                payload = parse(payload)
            elif not isinstance(payload, (LearningPayload, LearningPayloadV2)):
                raise TypeError("generator returned no learning payload")
            session.refresh(job, with_for_update=True)
            publish(
                session,
                job,
                payload,
                owner=owner,
                model_provider=getattr(self.settings, "llm_base_url", ""),
                model_name=getattr(self.settings, "llm_model", ""),
                quality_report={
                    **(getattr(generator, "last_report", None) or {}),
                    "generationSeconds": round(time.monotonic() - started, 2),
                },
            )
            session.commit()
        except Exception as error:  # noqa: BLE001 - error text is stored as a safe code
            session.rollback()
            job = session.get(LearningJob, job_id, with_for_update=True)
            if job and job.lease_owner == owner and job.status == "RUNNING":
                fail(
                    session,
                    job,
                    type(error).__name__,
                    str(error)[:300],
                    max_attempts=getattr(
                        self.settings, "learning_max_attempts", MAX_ATTEMPTS
                    ),
                )
            session.commit()
            logger.warning("learning job %s failed: %s", job_id, type(error).__name__)
        return True

    @staticmethod
    def _knowledge_id(session: Session, job: LearningJob) -> str:
        from app.models import LearningProfile

        profile = session.get(LearningProfile, job.profile_id)
        return profile.knowledge_id if profile else ""

    @staticmethod
    def _document_id(session: Session, job: LearningJob) -> str | None:
        from app.models import LearningProfile

        profile = session.get(LearningProfile, job.profile_id)
        return profile.document_id if profile else None

    @staticmethod
    def _technology_version(session: Session, job: LearningJob) -> str:
        from app.models import LearningProfile

        profile = session.get(LearningProfile, job.profile_id)
        return profile.technology_version if profile else "unspecified"
