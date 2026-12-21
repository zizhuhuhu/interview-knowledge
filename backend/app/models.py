from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def uid() -> str:
    return str(uuid4())


class AdminUser(Base):
    __tablename__ = "admin_users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(100), default="管理员")
    role: Mapped[str] = mapped_column(String(20), default="admin")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RevokedToken(Base):
    __tablename__ = "revoked_jwt_tokens"
    jti: Mapped[str] = mapped_column(String(36), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class RefreshGrant(Base):
    __tablename__ = "jwt_refresh_grants"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("admin_users.id"), index=True)
    current_jti_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class LoginThrottle(Base):
    __tablename__ = "login_throttles"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    window_start: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(200))
    original_name: Mapped[str] = mapped_column(String(200))
    scope: Mapped[str] = mapped_column(String(100), default="Java 后端校招")
    description: Mapped[str] = mapped_column(Text, default="")
    object_key: Mapped[str] = mapped_column(String(100), unique=True)
    cover_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    storage_backend: Mapped[str] = mapped_column(String(16), default="local", server_default="local")
    byte_size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(30), default="UPLOADED", index=True)
    stage: Mapped[str] = mapped_column(String(100), default="已上传")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    segments: Mapped[list] = mapped_column(JSON, default=list)
    segment_count: Mapped[int] = mapped_column(Integer, default=0)
    knowledge_ids: Mapped[list] = mapped_column(JSON, default=list)
    relation_ids: Mapped[list] = mapped_column(JSON, default=list)
    extraction_status: Mapped[str] = mapped_column(
        String(30), default="NOT_RUN", index=True
    )
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    processed_segments: Mapped[int] = mapped_column(Integer, default=0)
    extraction_progress: Mapped[int] = mapped_column(Integer, default=0)
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    active_learning_outline_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True
    )
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("admin_users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ParseTask(Base):
    __tablename__ = "parse_tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="TEXT", index=True)
    status: Mapped[str] = mapped_column(String(30), default="QUEUED", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "admin_audit_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    actor_id: Mapped[str] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(100))
    resource_id: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class KnowledgeCandidate(Base):
    """Model output stays a candidate: only an explicit approval writes the graph."""

    __tablename__ = "knowledge_candidates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    origin: Mapped[str] = mapped_column(String(20), default="EXTRACT")
    level: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    importance: Mapped[float] = mapped_column(Float, default=0.0)
    matched_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_knowledge_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

class LearningProfile(Base):
    """One learning context for a knowledge node: document scope + tech version."""

    __tablename__ = "learning_profiles"
    __table_args__ = (
        UniqueConstraint(
            "knowledge_id",
            "context_key",
            "technology_version",
            name="uq_learning_profile_context",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    knowledge_id: Mapped[str] = mapped_column(String(36), index=True)
    context_key: Mapped[str] = mapped_column(String(64), default="global")
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    technology_version: Mapped[str] = mapped_column(String(50), default="unspecified")
    active_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    manual_overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    state: Mapped[str] = mapped_column(String(30), default="NOT_GENERATED", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LearningVersion(Base):
    """Immutable generated payload. Publishing only switches the active version."""

    __tablename__ = "learning_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("learning_profiles.id"), index=True
    )
    input_hash: Mapped[str] = mapped_column(String(64), index=True)
    schema_version: Mapped[str] = mapped_column(String(40), default="learning.v1")
    policy_version: Mapped[str] = mapped_column(String(40), default="policy.v0")
    prompt_version: Mapped[str] = mapped_column(String(40), default="prompt.v0")
    model_provider: Mapped[str] = mapped_column(String(60), default="")
    model_name: Mapped[str] = mapped_column(String(100), default="")
    reference_set_hash: Mapped[str] = mapped_column(String(64), default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    quality_report: Mapped[dict] = mapped_column(JSON, default=dict)
    origin: Mapped[str] = mapped_column(String(10), default="AUTO")
    previous_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class LearningJob(Base):
    """Durable queue entry; one active job per profile and input hash."""

    __tablename__ = "learning_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("learning_profiles.id"), index=True
    )
    input_hash: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[str] = mapped_column(String(50), default="")
    error_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    safe_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(36), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DocumentLearningOutline(Base):
    """Versioned teaching organization for one document.

    Sections are snapshot data, not new graph nodes: the public knowledge graph
    keeps its verified identities, while the outline only records how this
    document groups them for learning.
    """

    __tablename__ = "document_learning_outlines"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "outline_version", name="uq_outline_version"
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    outline_version: Mapped[int] = mapped_column(Integer, default=1)
    input_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    text_revision_hash: Mapped[str] = mapped_column(String(64), default="")
    policy_version: Mapped[str] = mapped_column(String(50), default="outline.v1")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    quality_report: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ReferenceSnapshot(Base):
    """Cached allow-listed technical reference used as claim support."""

    __tablename__ = "learning_reference_snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    url: Mapped[str] = mapped_column(String(500), index=True)
    version: Mapped[str] = mapped_column(String(50), default="unspecified")
    title: Mapped[str] = mapped_column(String(300), default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    excerpt: Mapped[str] = mapped_column(Text, default="")
    fetch_status: Mapped[str] = mapped_column(String(20), default="PENDING")
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Member(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    email: Mapped[str] = mapped_column(String(254),unique=True)
    avatar_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    avatar_storage: Mapped[str | None] = mapped_column(String(16), nullable=True)
    display_name: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    token_version: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_login: Mapped[datetime | None]

class MemberGrant(Base):
    __tablename__ = "user_refresh_grants"
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"),index=True)
    current_jti_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(index=True)
    revoked_at: Mapped[datetime | None]

class UserDocument(Base):
    __tablename__ = "user_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    original_name: Mapped[str] = mapped_column(String(200))
    object_key: Mapped[str] = mapped_column(String(100), unique=True)
    storage_backend: Mapped[str] = mapped_column(String(16), default="local")
    byte_size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), default="UPLOADED")
    parse_status: Mapped[str] = mapped_column(String(30), default="NOT_PARSED", index=True)
    parse_stage: Mapped[str] = mapped_column(String(100), default="")
    parse_progress: Mapped[int] = mapped_column(Integer, default=0)
    parse_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ResumeParseTask(Base):
    """Durable background queue for member resume parsing and knowledge matching."""

    __tablename__ = "resume_parse_tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    resume_id: Mapped[str] = mapped_column(
        ForeignKey("user_documents.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ResumeAnalysis(Base):
    """Private structured parsing, PII redaction, and knowledge matching snapshot."""

    __tablename__ = "resume_analyses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    resume_id: Mapped[str] = mapped_column(
        ForeignKey("user_documents.id", ondelete="CASCADE"), unique=True, index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    source_sha256: Mapped[str] = mapped_column(String(64), default="")
    redacted_segments: Mapped[list] = mapped_column(JSON, default=list)
    redaction_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    structured_profile: Mapped[dict] = mapped_column(JSON, default=dict)
    extracted_skills: Mapped[list] = mapped_column(JSON, default=list)
    matched_knowledge_ids: Mapped[list] = mapped_column(JSON, default=list)
    unmatched_skills: Mapped[list] = mapped_column(JSON, default=list)
    extraction_mode: Mapped[str] = mapped_column(String(20), default="RULE_ONLY")
    model_name: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EmailChallenge(Base):
    __tablename__ = "email_challenges"
    key: Mapped[str] = mapped_column(String(64),primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[datetime] = mapped_column(index=True)
