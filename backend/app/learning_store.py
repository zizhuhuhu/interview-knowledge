"""Persistence, queue and publication rules for the learning layer (P1).

Everything here is deterministic and model-free: generators are injected by the
caller, so tests run without a model and reads never trigger generation.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.learning_outline_store import current as current_outline
from app.learning_outline_store import latest as latest_outline
from app.learning_payloads import parse as parse_payload
from app.learning_policy import policy_fingerprint
from app.learning_schemas import (
    DIMENSION_ORDER,
    DimensionState,
    Evidence,
    Freshness,
    LearningItem,
    LearningPayload,
    LearningSummary,
    ProfileState,
)
from app.learning_v2 import (
    ArticleDimension,
    ComparisonDimension,
    DimensionDetail,
    LearningPayloadV2,
    LearningSummaryV2,
    dimension_state,
    dimension_title,
    summary_dimensions,
)
from app.models import Document, LearningJob, LearningProfile, LearningVersion, utcnow

GLOBAL_CONTEXT = "global"
POLICY_VERSION = policy_fingerprint()
PROMPT_VERSION = "subject-articles.v3-lesson-design"
DEFAULT_VERSION = "unspecified"
MAX_ATTEMPTS = 3
LEASE_SECONDS = 300
ACTIVE_JOB_STATES = ("QUEUED", "RUNNING")


class LeaseLost(RuntimeError):
    """The job no longer owns its lease, so its result must be discarded."""


class LearningConflict(RuntimeError):
    """A base version or identifier no longer matches the stored state."""


def context_key(document_id: str | None) -> str:
    return document_id or GLOBAL_CONTEXT


def compute_input_hash(
    *,
    knowledge_id: str,
    context: str,
    technology_version: str,
    document_revision: str = "",
    policy_version: str = POLICY_VERSION,
    prompt_version: str = PROMPT_VERSION,
    model_provider: str = "",
    model_name: str = "",
    reference_set_hash: str = "",
    schema_version: str = "learning.v2",
) -> str:
    """Every input that can change the teaching content participates in the key."""

    material = {
        "knowledgeId": knowledge_id,
        "context": context,
        "technologyVersion": technology_version,
        "documentRevision": document_revision,
        "policy": policy_version,
        "prompt": prompt_version,
        "model": f"{model_provider}/{model_name}",
        "references": reference_set_hash,
        "schema": schema_version,
    }
    encoded = json.dumps(material, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def document_revision(session: Session, document: Document) -> str:
    outline = current_outline(session, document) or latest_outline(session, document.id)
    return f"{document.sha256}:{outline.input_hash if outline else ''}"


def find_profile(
    session: Session,
    knowledge_id: str,
    document_id: str | None = None,
    technology_version: str = DEFAULT_VERSION,
) -> LearningProfile | None:
    return session.scalar(
        select(LearningProfile).where(
            LearningProfile.knowledge_id == knowledge_id,
            LearningProfile.context_key == context_key(document_id),
            LearningProfile.technology_version
            == (technology_version or DEFAULT_VERSION),
        )
    )


def find_ready_profile(
    session: Session,
    knowledge_id: str,
    technology_version: str = DEFAULT_VERSION,
) -> LearningProfile | None:
    """Return the latest ready profile for a knowledge node across active documents."""

    version = technology_version or DEFAULT_VERSION
    doc_profile = session.scalar(
        select(LearningProfile)
        .join(Document, LearningProfile.document_id == Document.id)
        .where(
            LearningProfile.knowledge_id == knowledge_id,
            LearningProfile.technology_version == version,
            LearningProfile.active_version_id.is_not(None),
            Document.deleted_at.is_(None),
        )
        .order_by(LearningProfile.updated_at.desc(), LearningProfile.id)
        .limit(1)
    )
    if doc_profile is not None:
        return doc_profile
    return session.scalar(
        select(LearningProfile)
        .where(
            LearningProfile.knowledge_id == knowledge_id,
            LearningProfile.technology_version == version,
            LearningProfile.active_version_id.is_not(None),
        )
        .order_by(LearningProfile.updated_at.desc(), LearningProfile.id)
        .limit(1)
    )


def ensure_profile(
    session: Session,
    *,
    knowledge_id: str,
    document_id: str | None = None,
    technology_version: str = DEFAULT_VERSION,
) -> LearningProfile:
    profile = find_profile(session, knowledge_id, document_id, technology_version)
    if profile is not None:
        return profile
    profile = LearningProfile(
        knowledge_id=knowledge_id,
        context_key=context_key(document_id),
        document_id=document_id,
        technology_version=technology_version or DEFAULT_VERSION,
        state=ProfileState.NOT_GENERATED.value,
    )
    try:
        with session.begin_nested():
            session.add(profile)
            session.flush()
    except IntegrityError:
        # An approval and a concurrent reader can both create the same context.
        profile = session.scalar(
            select(LearningProfile)
            .where(
                LearningProfile.knowledge_id == knowledge_id,
                LearningProfile.context_key == context_key(document_id),
                LearningProfile.technology_version
                == (technology_version or DEFAULT_VERSION),
            )
            .with_for_update()
        )
        if profile is None:
            raise
    return profile


def active_job(
    session: Session, profile: LearningProfile, digest: str, *, lock: bool = False
) -> LearningJob | None:
    query = (
        select(LearningJob)
        .where(
            LearningJob.profile_id == profile.id,
            LearningJob.input_hash == digest,
            LearningJob.status.in_(ACTIVE_JOB_STATES),
        )
        .order_by(LearningJob.created_at.desc())
        .limit(1)
    )
    return session.scalar(query.with_for_update() if lock else query)


def enqueue(
    session: Session,
    profile: LearningProfile,
    digest: str,
    requested_by: str = "",
) -> tuple[LearningJob, bool]:
    """Idempotent: an equivalent queued or running job is reused, not duplicated."""

    existing = active_job(session, profile, digest, lock=True)
    if existing is not None:
        return existing, False
    job = LearningJob(
        profile_id=profile.id,
        input_hash=digest,
        status="QUEUED",
        available_at=utcnow(),
        requested_by=requested_by,
    )
    session.add(job)
    profile.state = ProfileState.QUEUED.value
    profile.updated_at = utcnow()
    session.flush()
    return job, True


def enqueue_missing_learning(
    session: Session, document: Document, knowledge_id: str, schema_version: str
) -> None:
    profile = ensure_profile(
        session, knowledge_id=knowledge_id, document_id=document.id
    )
    digest = compute_input_hash(
        knowledge_id=knowledge_id,
        context=document.id,
        technology_version=DEFAULT_VERSION,
        document_revision=document_revision(session, document),
    )
    version = (
        session.get(LearningVersion, profile.active_version_id)
        if profile.active_version_id
        else None
    )
    if (
        version
        and version.input_hash == digest
        and version.schema_version == schema_version
    ):
        return
    enqueue(session, profile, digest, requested_by="candidate-approval")


def recover_expired(
    session: Session, now: datetime | None = None, *, max_attempts: int = MAX_ATTEMPTS
) -> int:
    """Return jobs whose worker died to the queue instead of waiting forever."""

    moment = now or utcnow()
    stale_ids = session.scalars(
        select(LearningJob.id).where(
            LearningJob.status == "RUNNING", LearningJob.lease_until < moment
        )
    ).all()
    recovered = 0
    for job_id in stale_ids:
        job = session.get(
            LearningJob, job_id, populate_existing=True, with_for_update=True
        )
        if (
            job
            and job.status == "RUNNING"
            and job.lease_until
            and job.lease_until < moment
        ):
            if fail(
                session,
                job,
                "LEASE_EXPIRED",
                "学习任务执行超时",
                max_attempts=max_attempts,
            ):
                job.available_at = moment
                job.stage = "lease-expired"
            recovered += 1
    return recovered


def claim(
    session: Session,
    owner: str,
    lease_seconds: int = LEASE_SECONDS,
    attempts: int = MAX_ATTEMPTS,
) -> LearningJob | None:
    """Take the oldest runnable job. Expired leases are requeued first."""

    recover_expired(session, max_attempts=attempts)
    moment = utcnow()
    statement = (
        select(LearningJob)
        .where(
            LearningJob.status == "QUEUED",
            LearningJob.available_at <= moment,
            LearningJob.attempts < attempts,
        )
        .order_by(LearningJob.created_at)
        .limit(1)
    )
    if session.get_bind().dialect.name == "mysql":
        statement = statement.with_for_update(skip_locked=True)
    job = session.scalar(statement)
    if job is None:
        return None
    job.status = "RUNNING"
    job.attempts += 1
    job.lease_owner = owner
    job.lease_until = moment + timedelta(seconds=lease_seconds)
    job.stage = "generating"
    job.progress = 10
    profile = session.get(LearningProfile, job.profile_id)
    if profile is not None:
        profile.state = ProfileState.RUNNING.value
        profile.updated_at = moment
    session.flush()
    return job


def publish(
    session: Session,
    job: LearningJob,
    payload: LearningPayload | LearningPayloadV2,
    *,
    owner: str | None = None,
    model_provider: str = "",
    model_name: str = "",
    quality_report: dict | None = None,
    origin: str = "AUTO",
) -> LearningVersion:
    """Atomically switch the active version. A lost lease aborts the write."""

    profile = session.scalar(
        select(LearningProfile)
        .where(LearningProfile.id == job.profile_id)
        .with_for_update()
    )
    if profile is None:
        raise LeaseLost("profile no longer exists")
    if job.status != "RUNNING":
        raise LeaseLost("job is not running")
    if owner is not None and job.lease_owner != owner:
        raise LeaseLost("job lease moved to another worker")

    version = LearningVersion(
        profile_id=profile.id,
        input_hash=job.input_hash,
        schema_version=payload.schemaVersion,
        policy_version=POLICY_VERSION,
        prompt_version=PROMPT_VERSION,
        model_provider=model_provider,
        model_name=model_name,
        payload=payload.model_dump(mode="json"),
        quality_report={
            **(quality_report or {}),
            "attempts": job.attempts,
            # The retry only succeeded because the earlier attempt failed; keep
            # that reason on the version for diagnosis.
            "previousError": job.error_code,
        },
        origin=origin,
        previous_version_id=profile.active_version_id,
    )
    session.add(version)
    session.flush()

    profile.active_version_id = version.id
    profile.state = ProfileState.READY.value
    profile.updated_at = utcnow()
    job.status = "DONE"
    job.progress = 100
    job.stage = "published"
    job.result_version_id = version.id
    job.finished_at = utcnow()
    job.lease_owner = None
    job.lease_until = None
    job.error_code = None
    job.safe_error = None
    session.flush()
    return version


def fail(
    session: Session,
    job: LearningJob,
    code: str,
    message: str,
    *,
    retry: bool = True,
    max_attempts: int = MAX_ATTEMPTS,
) -> bool:
    """Record a safe error. Returns True when the job will be retried."""

    job.error_code = code[:50]
    job.safe_error = message[:500]
    job.lease_owner = None
    job.lease_until = None
    retryable = retry and job.attempts < max_attempts
    profile = session.get(LearningProfile, job.profile_id)
    if retryable:
        job.status = "QUEUED"
        job.stage = "retry"
        job.available_at = utcnow() + timedelta(seconds=min(60, 2**job.attempts))
        if profile is not None:
            profile.state = ProfileState.QUEUED.value
    else:
        job.status = "FAILED"
        job.stage = "failed"
        job.finished_at = utcnow()
        if profile is not None and not profile.active_version_id:
            profile.state = ProfileState.FAILED.value
    session.flush()
    return retryable


def _dimension_state(state: ProfileState) -> list[DimensionState]:
    return [
        DimensionState(id=dimension, state=state, total=0)
        for dimension in DIMENSION_ORDER
    ]


def summary(
    session: Session,
    profile: LearningProfile,
    *,
    expected_hash: str | None = None,
) -> LearningSummary | LearningSummaryV2:
    """Read-only projection of the active version; never calls a model."""

    version = (
        session.get(LearningVersion, profile.active_version_id)
        if profile.active_version_id
        else None
    )
    try:
        state = ProfileState(profile.state)
    except ValueError:
        state = ProfileState.NOT_GENERATED

    if version is None:
        return LearningSummary(
            profileId=profile.id,
            knowledgeId=profile.knowledge_id,
            documentId=profile.document_id,
            technologyVersion=profile.technology_version,
            state=state,
            versionId=None,
            freshness=Freshness.UNKNOWN,
            dimensions=_dimension_state(state),
        )

    payload = parse_payload(version.payload)
    if isinstance(payload, LearningPayloadV2):
        return _summary_v2(profile, version, payload, expected_hash)
    dimensions = [
        DimensionState(
            id=dimension.id,
            state=ProfileState.READY if dimension.items else ProfileState.NOT_GENERATED,
            total=len(dimension.items),
            items=dimension.items,
        )
        for dimension in payload.dimensions
    ]
    freshness = (
        Freshness.STALE
        if expected_hash and expected_hash != version.input_hash
        else Freshness.CURRENT
    )
    return LearningSummary(
        profileId=profile.id,
        knowledgeId=profile.knowledge_id,
        documentId=profile.document_id,
        technologyVersion=version.payload.get(
            "technologyVersion", profile.technology_version
        ),
        state=ProfileState.READY,
        versionId=version.id,
        freshness=freshness,
        schemaVersion=version.schema_version,
        dimensions=dimensions,
    )


def _summary_v2(
    profile: LearningProfile,
    version: LearningVersion,
    payload: LearningPayloadV2,
    expected_hash: str | None,
) -> LearningSummaryV2:
    """Whole-article dimensions; a dimension without a body stays visibly empty."""

    dimensions = summary_dimensions(payload)
    readable = [dimension for dimension in dimensions if dimension.total > 0]
    if not readable:
        state = ProfileState.NOT_GENERATED
    elif len(readable) == len(dimensions):
        state = ProfileState.READY
    else:
        state = ProfileState.PARTIAL
    freshness = (
        Freshness.STALE
        if expected_hash and expected_hash != version.input_hash
        else Freshness.CURRENT
    )
    return LearningSummaryV2(
        profileId=profile.id,
        knowledgeId=profile.knowledge_id,
        documentId=profile.document_id,
        technologyVersion=payload.technologyVersion,
        state=state,
        versionId=version.id,
        freshness=freshness,
        outlineVersionId=payload.outlineVersionId,
        dimensions=dimensions,
    )


def dimension_detail(
    session: Session,
    profile: LearningProfile,
    version_id: str,
    dimension_id: str,
) -> DimensionDetail:
    """Read one v2 dimension as a whole; v1 versions keep the item endpoint."""

    version = session.get(LearningVersion, version_id)
    if version is None or version.profile_id != profile.id:
        raise LearningConflict("version does not belong to the profile")
    payload = parse_payload(version.payload)
    if not isinstance(payload, LearningPayloadV2):
        raise LearningConflict("该版本使用 learning.v1，请按条目阅读")
    target = next(
        (item for item in payload.dimensions if item.id.value == dimension_id), None
    )
    if target is None:
        raise LearningConflict("dimension does not exist in this version")
    used: set[str] = set()
    if isinstance(target, ComparisonDimension):
        for entry in target.items:
            for claim in entry.claims:
                used.update(claim.supportIds + claim.contextIds)
    elif isinstance(target, ArticleDimension) and target.article is not None:
        for claim in target.article.claims:
            used.update(claim.supportIds + claim.contextIds)
    return DimensionDetail(
        versionId=version.id,
        dimensionId=target.id,
        presentation=(
            "COMPARISONS" if isinstance(target, ComparisonDimension) else "ARTICLE"
        ),
        state=dimension_state(target),
        title=dimension_title(target),
        article=target.article if isinstance(target, ArticleDimension) else None,
        items=target.items if isinstance(target, ComparisonDimension) else [],
        evidence=[entry for entry in payload.evidence if entry.id in used],
    )


def item_detail(
    session: Session, profile: LearningProfile, version_id: str, item_id: str
) -> tuple[LearningItem, str, list[Evidence]]:
    version = session.get(LearningVersion, version_id)
    if version is None or version.profile_id != profile.id:
        raise LearningConflict("version does not belong to the profile")
    payload = parse_payload(version.payload)
    if isinstance(payload, LearningPayloadV2):
        from app.learning_schemas import Comparison, Origin

        comparison = next(
            d for d in payload.dimensions if isinstance(d, ComparisonDimension)
        )
        entry = next((item for item in comparison.items if item.id == item_id), None)
        if entry is None:
            raise LearningConflict("comparison item does not exist in this version")
        item = LearningItem(
            id=entry.id,
            title=f"与 {entry.peer.name} 对比",
            summary=entry.purpose or "差异与选择",
            priority=entry.priority,
            order=entry.order,
            origins=list(dict.fromkeys(c.origin for c in entry.claims))
            or [Origin.GENERATED],
            bodyMarkdown=entry.interviewAnswer.text,
            claims=entry.claims,
            relatedConcepts=[entry.peer],
            comparison=Comparison(
                peer=entry.peer, purpose=entry.purpose, rows=entry.rows
            ),
        )
        used = {eid for c in entry.claims for eid in c.supportIds + c.contextIds}
        return item, "comparison", [e for e in payload.evidence if e.id in used]
    for dimension in payload.dimensions:
        for item in dimension.items:
            if item.id != item_id:
                continue
            used = {
                evidence_id
                for claim in item.claims
                for evidence_id in claim.supportIds + claim.contextIds
            }
            evidence = [entry for entry in payload.evidence if entry.id in used]
            return item, dimension.id.value, evidence
    raise LearningConflict("item does not exist in this version")


def list_versions(
    session: Session, profile: LearningProfile
) -> Iterable[LearningVersion]:
    return session.scalars(
        select(LearningVersion)
        .where(LearningVersion.profile_id == profile.id)
        .order_by(LearningVersion.created_at.desc())
    ).all()


def activate(
    session: Session, profile: LearningProfile, version_id: str
) -> LearningProfile:
    version = session.get(LearningVersion, version_id)
    if version is None or version.profile_id != profile.id:
        raise LearningConflict("version does not belong to the profile")
    profile.active_version_id = version.id
    profile.state = ProfileState.READY.value
    profile.updated_at = utcnow()
    session.flush()
    return profile


def manual_version(
    session: Session,
    profile: LearningProfile,
    *,
    base_version_id: str,
    overrides: dict[str, dict],
    owner: str = "",
) -> LearningVersion:
    """Apply administrator edits on top of an immutable base version."""

    if profile.active_version_id != base_version_id:
        raise LearningConflict("base version is no longer active")
    base = session.get(LearningVersion, base_version_id)
    if base is None:
        raise LearningConflict("base version is missing")

    draft = copy.deepcopy(base.payload)
    changed = 0
    for dimension in draft.get("dimensions", []):
        for item in dimension.get("items", []):
            patch = overrides.get(item.get("id", ""))
            if not patch:
                continue
            for key in ("title", "summary", "bodyMarkdown", "caveats"):
                if key in patch:
                    item[key] = patch[key]
            changed += 1
    if not changed:
        raise LearningConflict("no override matched an item id")

    payload = LearningPayload.model_validate(draft)
    version = LearningVersion(
        profile_id=profile.id,
        input_hash=base.input_hash,
        schema_version=base.schema_version,
        policy_version=base.policy_version,
        prompt_version=base.prompt_version,
        model_provider=base.model_provider,
        model_name=base.model_name,
        reference_set_hash=base.reference_set_hash,
        payload=payload.model_dump(mode="json"),
        quality_report={**base.quality_report, "editedBy": owner},
        origin="MANUAL",
        previous_version_id=base.id,
    )
    session.add(version)
    session.flush()
    profile.active_version_id = version.id
    profile.updated_at = utcnow()
    session.flush()
    return version
