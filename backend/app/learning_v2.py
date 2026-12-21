"""learning.v2 contract: five dimension articles plus multiple comparison entries.

v1 turned every teaching point into its own item, which pushed putVal, resize and
load factor into the same directory level as HashMap itself. v2 keeps the six
dimensions but changes what one dimension is: five of them are a single coherent
article that can be read and spoken as an interview answer, and only the
comparison dimension expands into several peer-specific entries.

v1 payloads stay readable; this module never mutates them.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from app.learning_schemas import (
    DIMENSION_LIMITS,
    DIMENSION_ORDER,
    DIMENSION_TITLES,
    Claim,
    CodeExample,
    ComparisonRow,
    DimensionId,
    Evidence,
    EvidenceKind,
    Freshness,
    Origin,
    Priority,
    ProfileState,
    RelatedConcept,
    ShortText,
    Strict,
    Verification,
)

SCHEMA_VERSION = "learning.v2"
OBJECTIVE_KEY = re.compile(r"^[a-z0-9][a-z0-9._-]{2,119}$")

ARTICLE_DIMENSIONS: tuple[DimensionId, ...] = tuple(
    dimension for dimension in DIMENSION_ORDER if dimension is not DimensionId.COMPARISON
)

ARTICLE_SECTION_LIMIT = 8
FOLLOW_UP_LIMIT = 6
COMPARISON_ENTRY_LIMIT = DIMENSION_LIMITS[DimensionId.COMPARISON]
COMPARISON_DECISION_LIMIT = 4


class Presentation(StrEnum):
    ARTICLE = "ARTICLE"
    COMPARISONS = "COMPARISONS"


class InterviewAnswer(Strict):
    """A complete answer the learner could say aloud, not advice about answering."""

    text: str = Field(min_length=20, max_length=2000)
    claimIds: list[str] = Field(default_factory=list, max_length=10)


class FollowUp(Strict):
    question: ShortText
    answer: str = Field(min_length=10, max_length=1200)
    claimIds: list[str] = Field(default_factory=list, max_length=8)


class ArticleSection(Strict):
    id: str = Field(min_length=1, max_length=120)
    objectiveKey: str = Field(min_length=3, max_length=120)
    title: ShortText
    bodyMarkdown: str = Field(min_length=1, max_length=6000)
    claimIds: list[str] = Field(default_factory=list, max_length=12)
    sourceConceptIds: list[str] = Field(default_factory=list, max_length=12)
    codeExamples: list[CodeExample] = Field(default_factory=list, max_length=3)

    @field_validator("objectiveKey")
    @classmethod
    def _stable_key(cls, value: str) -> str:
        if not OBJECTIVE_KEY.match(value):
            raise ValueError("objectiveKey must be a stable lowercase dotted key")
        return value


class Article(Strict):
    id: str = Field(min_length=1, max_length=120)
    title: ShortText
    interviewAnswer: InterviewAnswer
    sections: list[ArticleSection] = Field(default_factory=list, max_length=ARTICLE_SECTION_LIMIT)
    followUps: list[FollowUp] = Field(default_factory=list, max_length=FOLLOW_UP_LIMIT)
    relatedConcepts: list[RelatedConcept] = Field(default_factory=list, max_length=8)
    claims: list[Claim] = Field(default_factory=list, max_length=20)
    caveats: list[str] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def _references_are_closed(self) -> Article:
        claims = {claim.id: claim for claim in self.claims}
        if len(claims) != len(self.claims):
            raise ValueError("claim ids must be unique within an article")
        section_ids = [section.id for section in self.sections]
        if len(set(section_ids)) != len(section_ids):
            raise ValueError("section ids must be unique within an article")
        objectives = [section.objectiveKey for section in self.sections]
        if len(set(objectives)) != len(objectives):
            raise ValueError("objectiveKey must be unique within an article")
        used = list(self.interviewAnswer.claimIds)
        for section in self.sections:
            used.extend(section.claimIds)
        for follow_up in self.followUps:
            used.extend(follow_up.claimIds)
        missing = sorted(set(used) - set(claims))
        if missing:
            raise ValueError(f"article references unknown claims: {missing}")
        for claim in self.claims:
            if claim.verification in {
                Verification.VERIFIED_DOCUMENT,
                Verification.VERIFIED_REFERENCE,
            } and not claim.supportIds:
                raise ValueError(f"verified claim {claim.id} needs support")
        return self


class ComparisonEntry(Strict):
    """One peer-specific comparison; keeps the v1 core/supplementary priority."""

    id: str = Field(min_length=1, max_length=120)
    peer: RelatedConcept
    priority: Priority = Priority.CORE
    order: int = Field(default=0, ge=0, le=99)
    purpose: str = Field(default="", max_length=300)
    rows: list[ComparisonRow] = Field(default_factory=list, max_length=8)
    decisionClaimIds: list[str] = Field(
        default_factory=list, max_length=COMPARISON_DECISION_LIMIT
    )
    interviewAnswer: InterviewAnswer
    claims: list[Claim] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def _rows_resolve(self) -> ComparisonEntry:
        claims = {claim.id for claim in self.claims}
        if len(claims) != len(self.claims):
            raise ValueError("claim ids must be unique within a comparison")
        used = set(self.interviewAnswer.claimIds) | set(self.decisionClaimIds)
        for row in self.rows:
            used.update({row.leftClaimId, row.rightClaimId, *row.decisionClaimIds})
        missing = sorted(used - claims)
        if missing:
            raise ValueError(f"comparison references unknown claims: {missing}")
        if any(row.leftClaimId == row.rightClaimId for row in self.rows):
            raise ValueError("a comparison row cannot compare a claim with itself")
        return self


class ArticleDimension(Strict):
    id: DimensionId
    presentation: Literal["ARTICLE"] = "ARTICLE"
    state: ProfileState = ProfileState.READY
    article: Article | None = None

    @model_validator(mode="after")
    def _matches_id_and_state(self) -> ArticleDimension:
        if self.id is DimensionId.COMPARISON:
            raise ValueError("comparison must use the COMPARISONS presentation")
        if self.state in {ProfileState.READY, ProfileState.PARTIAL} and self.article is None:
            raise ValueError(f"{self.id} is {self.state} but carries no article")
        if self.article is not None and self.article.id != self.id.value:
            raise ValueError("article id must equal its dimension id")
        return self


class ComparisonDimension(Strict):
    id: DimensionId = DimensionId.COMPARISON
    presentation: Literal["COMPARISONS"] = "COMPARISONS"
    state: ProfileState = ProfileState.READY
    items: list[ComparisonEntry] = Field(
        default_factory=list, max_length=COMPARISON_ENTRY_LIMIT
    )

    @model_validator(mode="after")
    def _comparison_rules(self) -> ComparisonDimension:
        if self.id is not DimensionId.COMPARISON:
            raise ValueError("only the comparison dimension uses COMPARISONS")
        if len(self.items) > COMPARISON_ENTRY_LIMIT:
            raise ValueError("comparison allows at most four entries")
        core = sum(1 for item in self.items if item.priority is Priority.CORE)
        if core > 2:
            raise ValueError("comparison allows at most two core entries")
        if self.state in {ProfileState.READY, ProfileState.PARTIAL} and not self.items:
            raise ValueError("READY/PARTIAL comparison needs at least one entry")
        return self


Dimension = Annotated[
    ArticleDimension | ComparisonDimension, Field(discriminator="presentation")
]


class LearningPayloadV2(Strict):
    """Immutable v2 version payload; dimensions are articles, not item bags."""

    schemaVersion: Literal["learning.v2"] = "learning.v2"
    knowledgeId: str = Field(min_length=1, max_length=36)
    centerSemanticKey: str = Field(min_length=3, max_length=200)
    technologyVersion: str = Field(default="unspecified", max_length=50)
    outlineVersionId: str | None = Field(default=None, max_length=36)
    outlineInputHash: str = Field(default="", max_length=64)
    dimensions: list[Dimension]
    evidence: list[Evidence] = Field(default_factory=list, max_length=40)

    @field_validator("dimensions")
    @classmethod
    def _fixed_six(cls, value: list[Dimension]) -> list[Dimension]:
        ids = [dimension.id for dimension in value]
        if ids != list(DIMENSION_ORDER):
            raise ValueError("dimensions must contain all six ids in the fixed order")
        if sum(1 for item in value if item.presentation == Presentation.COMPARISONS) != 1:
            raise ValueError("exactly one dimension uses COMPARISONS")
        return value

    @model_validator(mode="after")
    def _evidence_is_closed(self) -> LearningPayloadV2:
        known = {item.id for item in self.evidence}
        if len(known) != len(self.evidence):
            raise ValueError("evidence ids must be unique")
        by_id = {item.id: item for item in self.evidence}
        claims: list[Claim] = []
        for dimension in self.dimensions:
            if isinstance(dimension, ComparisonDimension):
                for entry in dimension.items:
                    claims.extend(entry.claims)
                    if entry.peer.semanticKey == self.centerSemanticKey:
                        raise ValueError("a comparison cannot compare the concept with itself")
            elif dimension.article is not None:
                claims.extend(dimension.article.claims)
        for claim in claims:
            missing = sorted(set(claim.supportIds + claim.contextIds) - known)
            if missing:
                raise ValueError(
                    f"claim {claim.id} references unknown evidence: {missing}"
                )
            if (
                claim.origin is Origin.DOCUMENT
                and claim.verification is Verification.VERIFIED_DOCUMENT
                and not any(
                    by_id[evidence_id].kind is EvidenceKind.DOCUMENT
                    for evidence_id in claim.supportIds
                )
            ):
                raise ValueError(f"document claim {claim.id} needs document support")
        return self


class ComparisonSummary(Strict):
    """Enough to list comparison peers without shipping their full article."""

    id: str = Field(min_length=1, max_length=120)
    peer: ShortText
    priority: Priority = Priority.CORE
    order: int = Field(default=0, ge=0, le=99)


class DimensionSummaryV2(Strict):
    id: DimensionId
    presentation: Presentation
    state: ProfileState
    title: str = Field(default="", max_length=200)
    total: int = Field(default=0, ge=0, le=20)
    sections: int = Field(default=0, ge=0, le=ARTICLE_SECTION_LIMIT)
    entries: list[ComparisonSummary] = Field(default_factory=list, max_length=4)
    relatedConcepts: list[RelatedConcept] = Field(default_factory=list, max_length=4)


class LearningSummaryV2(Strict):
    """v2 summary: whole-article dimensions, plus comparable peers."""

    profileId: str = Field(min_length=1, max_length=36)
    knowledgeId: str = Field(min_length=1, max_length=36)
    documentId: str | None = Field(default=None, max_length=36)
    technologyVersion: str = Field(default="unspecified", max_length=50)
    state: ProfileState
    versionId: str | None = Field(default=None, max_length=36)
    freshness: Freshness = Freshness.UNKNOWN
    schemaVersion: Literal["learning.v2"] = "learning.v2"
    outlineVersionId: str | None = Field(default=None, max_length=36)
    readingMode: Literal["TOPIC", "BRIEF"] = "TOPIC"
    dimensions: list[DimensionSummaryV2] = Field(default_factory=list)

    @field_validator("dimensions")
    @classmethod
    def _fixed_order(cls, value: list[DimensionSummaryV2]) -> list[DimensionSummaryV2]:
        if [item.id for item in value] != list(DIMENSION_ORDER):
            raise ValueError("dimensions must contain all six ids in the fixed order")
        return value


class DimensionDetail(Strict):
    """One dimension read as a whole article, or the comparison catalogue."""

    versionId: str = Field(min_length=1, max_length=36)
    dimensionId: DimensionId
    presentation: Presentation
    state: ProfileState
    title: str = Field(default="", max_length=200)
    article: Article | None = None
    items: list[ComparisonEntry] = Field(
        default_factory=list, max_length=COMPARISON_ENTRY_LIMIT
    )
    evidence: list[Evidence] = Field(default_factory=list, max_length=40)


def dimension_title(dimension: ArticleDimension | ComparisonDimension) -> str:
    if isinstance(dimension, ComparisonDimension):
        return DIMENSION_TITLES[DimensionId.COMPARISON]
    if dimension.article is not None:
        return dimension.article.title
    return DIMENSION_TITLES[dimension.id]


def dimension_state(dimension: ArticleDimension | ComparisonDimension) -> ProfileState:
    """A dimension is only READY when it actually carries a readable body."""

    if isinstance(dimension, ComparisonDimension):
        return ProfileState.READY if dimension.items else ProfileState.NOT_GENERATED
    return ProfileState.READY if dimension.article is not None else ProfileState.NOT_GENERATED


def summary_dimensions(payload: LearningPayloadV2) -> list[DimensionSummaryV2]:
    dimensions: list[DimensionSummaryV2] = []
    for dimension in payload.dimensions:
        if isinstance(dimension, ComparisonDimension):
            dimensions.append(
                DimensionSummaryV2(
                    id=dimension.id,
                    presentation=Presentation.COMPARISONS,
                    state=dimension_state(dimension),
                    title=dimension_title(dimension),
                    total=len(dimension.items),
                    entries=[
                        ComparisonSummary(
                            id=entry.id,
                            peer=entry.peer.name,
                            priority=entry.priority,
                            order=entry.order,
                        )
                        for entry in dimension.items
                    ],
                )
            )
            continue
        article = dimension.article
        dimensions.append(
            DimensionSummaryV2(
                id=dimension.id,
                presentation=Presentation.ARTICLE,
                state=dimension_state(dimension),
                title=dimension_title(dimension),
                total=1 if article is not None else 0,
                sections=len(article.sections) if article is not None else 0,
                relatedConcepts=article.relatedConcepts[:4] if article is not None else [],
            )
        )
    return dimensions

