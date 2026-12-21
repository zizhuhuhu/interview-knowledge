"""Strict DTOs for the six-dimension learning layer.

The model never hands raw JSON to the browser: everything passes through these
models first. They encode the fixed dimension order, per-dimension budget, claim
level evidence and the rule that a comparison must name a different concept.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "learning.v1"


class DimensionId(StrEnum):
    BASICS = "basics"
    MECHANISM = "mechanism"
    PRACTICE = "practice"
    COMPARISON = "comparison"
    PREREQUISITES = "prerequisites"
    ADVANCED = "advanced"


DIMENSION_ORDER: tuple[DimensionId, ...] = (
    DimensionId.BASICS,
    DimensionId.MECHANISM,
    DimensionId.PRACTICE,
    DimensionId.COMPARISON,
    DimensionId.PREREQUISITES,
    DimensionId.ADVANCED,
)

DIMENSION_TITLES: dict[DimensionId, str] = {
    DimensionId.BASICS: "基本认识",
    DimensionId.MECHANISM: "工作原理",
    DimensionId.PRACTICE: "应用实践",
    DimensionId.COMPARISON: "对比辨析",
    DimensionId.PREREQUISITES: "前置关联",
    DimensionId.ADVANCED: "进阶拓展",
}

# Planning budget, not a quota: a dimension may stay empty.
DIMENSION_LIMITS: dict[DimensionId, int] = {
    DimensionId.BASICS: 2,
    DimensionId.MECHANISM: 3,
    DimensionId.PRACTICE: 2,
    DimensionId.COMPARISON: 4,
    DimensionId.PREREQUISITES: 2,
    DimensionId.ADVANCED: 2,
}

COMPARISON_CORE_LIMIT = 2


class Origin(StrEnum):
    DOCUMENT = "DOCUMENT"
    REFERENCE = "REFERENCE"
    GENERATED = "GENERATED"


class Priority(StrEnum):
    CORE = "CORE"
    SUPPLEMENTARY = "SUPPLEMENTARY"


class Verification(StrEnum):
    VERIFIED_DOCUMENT = "VERIFIED_DOCUMENT"
    VERIFIED_REFERENCE = "VERIFIED_REFERENCE"
    UNVERIFIED = "UNVERIFIED"
    REJECTED = "REJECTED"


class ProfileState(StrEnum):
    NOT_GENERATED = "NOT_GENERATED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    READY = "READY"
    PARTIAL = "PARTIAL"
    STALE = "STALE"
    FAILED = "FAILED"
    UNAVAILABLE = "UNAVAILABLE"
    AMBIGUOUS = "AMBIGUOUS"


class Freshness(StrEnum):
    CURRENT = "CURRENT"
    STALE = "STALE"
    UNKNOWN = "UNKNOWN"


class EvidenceKind(StrEnum):
    DOCUMENT = "DOCUMENT"
    REFERENCE = "REFERENCE"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


ShortText = Annotated[str, Field(min_length=1, max_length=200)]
LongText = Annotated[str, Field(min_length=1, max_length=4000)]


class DocumentEvidence(Strict):
    """A verbatim quote from the current document revision."""

    documentId: str = Field(min_length=1, max_length=36)
    segmentIndex: int = Field(ge=0)
    locator: str = Field(default="", max_length=300)
    quote: str = Field(min_length=1, max_length=2000)
    textRevisionHash: str = Field(default="", max_length=64)


class ReferenceEvidence(Strict):
    """A cached snapshot of an allow-listed technical reference."""

    snapshotId: str = Field(min_length=1, max_length=36)
    url: str = Field(min_length=1, max_length=500)
    title: str = Field(default="", max_length=300)
    version: str = Field(default="unspecified", max_length=50)
    contentHash: str = Field(default="", max_length=64)


class Evidence(Strict):
    id: str = Field(min_length=1, max_length=100)
    kind: EvidenceKind
    document: DocumentEvidence | None = None
    reference: ReferenceEvidence | None = None

    @model_validator(mode="after")
    def _payload_matches_kind(self) -> Evidence:
        if self.kind is EvidenceKind.DOCUMENT and self.document is None:
            raise ValueError("DOCUMENT evidence requires a document payload")
        if self.kind is EvidenceKind.REFERENCE and self.reference is None:
            raise ValueError("REFERENCE evidence requires a reference payload")
        return self


class Claim(Strict):
    """One traceable statement; several origins must be split into claims."""

    id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=600)
    origin: Origin
    supportIds: list[str] = Field(default_factory=list, max_length=8)
    contextIds: list[str] = Field(default_factory=list, max_length=8)
    verification: Verification = Verification.UNVERIFIED
    applicableVersions: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def _support_required_for_verified(self) -> Claim:
        if self.verification is Verification.REJECTED:
            raise ValueError("rejected claims must not be published")
        if self.verification in {
            Verification.VERIFIED_DOCUMENT,
            Verification.VERIFIED_REFERENCE,
        } and not self.supportIds:
            raise ValueError("verified claims require at least one support id")
        return self


class RelatedConcept(Strict):
    semanticKey: str = Field(min_length=3, max_length=200)
    name: ShortText
    knowledgeId: str | None = Field(default=None, max_length=36)


class ComparisonRow(Strict):
    axis: ShortText
    leftClaimId: str = Field(min_length=1, max_length=100)
    rightClaimId: str = Field(min_length=1, max_length=100)
    decisionClaimIds: list[str] = Field(default_factory=list, max_length=4)


class Comparison(Strict):
    peer: RelatedConcept
    purpose: str = Field(default="", max_length=300)
    rows: list[ComparisonRow] = Field(default_factory=list, max_length=8)


class CodeExample(Strict):
    language: str = Field(default="java", max_length=20)
    code: str = Field(min_length=1, max_length=2000)
    version: str = Field(default="unspecified", max_length=50)


class LearningItem(Strict):
    id: str = Field(min_length=1, max_length=120)
    title: ShortText
    summary: str = Field(min_length=1, max_length=300)
    priority: Priority = Priority.CORE
    order: int = Field(default=0, ge=0, le=99)
    origins: list[Origin] = Field(min_length=1, max_length=3)
    reasonCodes: list[str] = Field(default_factory=list, max_length=8)
    relatedConcepts: list[RelatedConcept] = Field(default_factory=list, max_length=6)
    bodyMarkdown: str = Field(default="", max_length=4000)
    claims: list[Claim] = Field(default_factory=list, max_length=12)
    comparison: Comparison | None = None
    codeExamples: list[CodeExample] = Field(default_factory=list, max_length=3)
    caveats: list[str] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def _claims_referenced_exist(self) -> LearningItem:
        known = {claim.id for claim in self.claims}
        if len(known) != len(self.claims):
            raise ValueError("claim ids must be unique within an item")
        if self.comparison is not None:
            if self.comparison.peer.semanticKey in {""}:
                raise ValueError("comparison peer needs a semantic key")
            used = {
                row.leftClaimId for row in self.comparison.rows
            } | {row.rightClaimId for row in self.comparison.rows} | {
                claim_id
                for row in self.comparison.rows
                for claim_id in row.decisionClaimIds
            }
            missing = sorted(used - known)
            if missing:
                raise ValueError(f"comparison references unknown claims: {missing}")
            if any(row.leftClaimId == row.rightClaimId for row in self.comparison.rows):
                raise ValueError("a comparison row cannot compare a claim with itself")
        return self


class DimensionState(Strict):
    id: DimensionId
    state: ProfileState
    total: int = Field(default=0, ge=0, le=20)
    items: list[LearningItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def _respects_budget(self) -> DimensionState:
        limit = DIMENSION_LIMITS[self.id]
        if len(self.items) > limit:
            raise ValueError(f"{self.id} allows at most {limit} items")
        if self.total < len(self.items):
            raise ValueError("total cannot be smaller than the published item count")
        if self.id is DimensionId.COMPARISON:
            core = sum(1 for item in self.items if item.priority is Priority.CORE)
            if core > COMPARISON_CORE_LIMIT:
                raise ValueError("comparison allows at most two core items")
        for item in self.items:
            if self.id is DimensionId.COMPARISON and item.comparison is None:
                raise ValueError("comparison items must carry a comparison block")
            if self.id is not DimensionId.COMPARISON and item.comparison is not None:
                raise ValueError("only comparison items may carry a comparison block")
        return self


class LearningSummary(Strict):
    """Payload returned by GET /admin/knowledge/{id}/learning."""

    profileId: str = Field(min_length=1, max_length=36)
    knowledgeId: str = Field(min_length=1, max_length=36)
    documentId: str | None = Field(default=None, max_length=36)
    technologyVersion: str = Field(default="unspecified", max_length=50)
    state: ProfileState
    versionId: str | None = Field(default=None, max_length=36)
    freshness: Freshness = Freshness.UNKNOWN
    schemaVersion: str = Field(default=SCHEMA_VERSION, max_length=40)
    dimensions: list[DimensionState] = Field(default_factory=list)

    @field_validator("dimensions")
    @classmethod
    def _fixed_order(cls, value: list[DimensionState]) -> list[DimensionState]:
        ids = [dimension.id for dimension in value]
        if ids != list(DIMENSION_ORDER):
            raise ValueError("dimensions must contain all six ids in the fixed order")
        return value

    @model_validator(mode="after")
    def _published_state_matches(self) -> LearningSummary:
        published = any(dimension.items for dimension in self.dimensions)
        if self.state in {ProfileState.READY, ProfileState.PARTIAL} and not published:
            raise ValueError("READY/PARTIAL requires at least one published item")
        if self.state is ProfileState.READY and not self.versionId:
            raise ValueError("READY requires a version id")
        return self


class LearningPayload(Strict):
    """Immutable version payload stored in learning_versions.payload."""

    schemaVersion: str = Field(default=SCHEMA_VERSION, max_length=40)
    knowledgeId: str = Field(min_length=1, max_length=36)
    centerSemanticKey: str = Field(min_length=3, max_length=200)
    technologyVersion: str = Field(default="unspecified", max_length=50)
    dimensions: list[DimensionState]
    evidence: list[Evidence] = Field(default_factory=list, max_length=40)

    @field_validator("dimensions")
    @classmethod
    def _fixed_order(cls, value: list[DimensionState]) -> list[DimensionState]:
        ids = [dimension.id for dimension in value]
        if ids != list(DIMENSION_ORDER):
            raise ValueError("dimensions must contain all six ids in the fixed order")
        return value

    @model_validator(mode="after")
    def _evidence_references_resolve(self) -> LearningPayload:
        known = {item.id for item in self.evidence}
        if len(known) != len(self.evidence):
            raise ValueError("evidence ids must be unique")
        for dimension in self.dimensions:
            for item in dimension.items:
                for claim in item.claims:
                    missing = sorted(set(claim.supportIds + claim.contextIds) - known)
                    if missing:
                        raise ValueError(
                            f"claim {claim.id} references unknown evidence: {missing}"
                        )
                    if (
                        claim.origin is Origin.DOCUMENT
                        and claim.verification is Verification.VERIFIED_DOCUMENT
                        and not any(
                            evidence.kind is EvidenceKind.DOCUMENT
                            and evidence.id in claim.supportIds
                            for evidence in self.evidence
                        )
                    ):
                        raise ValueError(
                            f"document claim {claim.id} needs document support"
                        )
        for dimension in self.dimensions:
            for item in dimension.items:
                if item.comparison is None:
                    continue
                if item.comparison.peer.semanticKey == self.centerSemanticKey:
                    raise ValueError("an item cannot compare the concept with itself")
        return self
