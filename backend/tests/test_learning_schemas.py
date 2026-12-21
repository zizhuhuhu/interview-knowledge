"""Contract tests for the six-dimension learning DTOs (P0)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.learning_schemas import (
    DIMENSION_LIMITS,
    DIMENSION_ORDER,
    DimensionId,
    DimensionState,
    Freshness,
    LearningPayload,
    LearningSummary,
    Priority,
    ProfileState,
)

FIXTURE = Path(__file__).parent / "fixtures" / "learning" / "arraylist.json"


def load_sample() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_arraylist_golden_sample_is_valid() -> None:
    payload = LearningPayload.model_validate(load_sample())

    assert [dimension.id for dimension in payload.dimensions] == list(DIMENSION_ORDER)
    comparison = next(
        dimension for dimension in payload.dimensions if dimension.id is DimensionId.COMPARISON
    )
    assert [item.priority for item in comparison.items[:2]] == [Priority.CORE, Priority.CORE]
    peers = [item.comparison.peer.semanticKey for item in comparison.items if item.comparison]
    # The course policy puts LinkedList first even though the graph has no such edge.
    assert peers[0] == "java:java.util.linkedlist"
    assert len(payload.evidence) >= 3


def test_dimension_order_is_fixed() -> None:
    sample = load_sample()
    sample["dimensions"] = list(reversed(sample["dimensions"]))

    with pytest.raises(ValidationError, match="fixed order"):
        LearningPayload.model_validate(sample)


def test_missing_dimension_is_rejected() -> None:
    sample = load_sample()
    sample["dimensions"] = sample["dimensions"][:-1]

    with pytest.raises(ValidationError, match="fixed order"):
        LearningPayload.model_validate(sample)


def test_item_budget_is_enforced() -> None:
    sample = load_sample()
    comparison = next(d for d in sample["dimensions"] if d["id"] == "comparison")
    template = comparison["items"][0]

    comparison["items"] = [copy.deepcopy(template) for _ in range(DIMENSION_LIMITS[DimensionId.COMPARISON] + 1)]
    for index, item in enumerate(comparison["items"]):
        item["id"] = f"duplicate-{index}"
    comparison["total"] = len(comparison["items"])

    with pytest.raises(ValidationError, match="at most"):
        LearningPayload.model_validate(sample)


def test_self_comparison_is_rejected() -> None:
    sample = load_sample()
    sample["dimensions"][3]["items"][0]["comparison"]["peer"]["semanticKey"] = sample["centerSemanticKey"]

    with pytest.raises(ValidationError, match="itself"):
        LearningPayload.model_validate(sample)


def test_comparison_must_reference_existing_claims() -> None:
    sample = load_sample()
    sample["dimensions"][3]["items"][0]["comparison"]["rows"][0]["leftClaimId"] = "missing-claim"

    with pytest.raises(ValidationError, match="unknown claims"):
        LearningPayload.model_validate(sample)


def test_claim_support_must_resolve_to_evidence() -> None:
    sample = load_sample()
    claim = sample["dimensions"][0]["items"][0]["claims"][0]
    claim["supportIds"] = ["ev-not-collected"]

    with pytest.raises(ValidationError, match="unknown evidence"):
        LearningPayload.model_validate(sample)


def test_document_claim_needs_document_support() -> None:
    sample = load_sample()
    claim = sample["dimensions"][4]["items"][0]["claims"][0]
    claim["origin"] = "DOCUMENT"
    claim["verification"] = "VERIFIED_DOCUMENT"
    claim["supportIds"] = ["ev-ref-arraylist"]

    with pytest.raises(ValidationError, match="needs document support"):
        LearningPayload.model_validate(sample)


def test_comparison_block_only_on_comparison_dimension() -> None:
    sample = load_sample()
    basics = sample["dimensions"][0]["items"][0]
    basics["comparison"] = {
        "peer": {"semanticKey": "java:java.util.vector", "name": "Vector", "knowledgeId": None},
        "purpose": "",
        "rows": [],
    }

    with pytest.raises(ValidationError, match="only comparison items"):
        LearningPayload.model_validate(sample)


def test_comparison_items_require_a_peer_block() -> None:
    sample = load_sample()
    sample["dimensions"][3]["items"][0]["comparison"] = None

    with pytest.raises(ValidationError, match="must carry a comparison block"):
        LearningPayload.model_validate(sample)


def test_summary_reports_all_six_dimensions() -> None:
    payload = LearningPayload.model_validate(load_sample())
    summary = LearningSummary(
        profileId="1e0f0b57-1f0a-4a4c-9f37-3c9f0f9f0001",
        knowledgeId=payload.knowledgeId,
        documentId="9e624bc4-9a06-4cd7-93e4-08453d6c4864",
        technologyVersion=payload.technologyVersion,
        state=ProfileState.READY,
        versionId="2f1a1c68-2a1b-4b5d-af48-4d0a1a0a0002",
        freshness=Freshness.CURRENT,
        dimensions=[
            DimensionState(
                id=dimension.id,
                state=ProfileState.READY,
                total=len(dimension.items),
                items=dimension.items,
            )
            for dimension in payload.dimensions
        ],
    )

    assert [dimension.id for dimension in summary.dimensions] == list(DIMENSION_ORDER)
    assert summary.dimensions[3].total == 4


def test_ready_summary_requires_published_items() -> None:
    with pytest.raises(ValidationError, match="READY/PARTIAL"):
        LearningSummary(
            profileId="1e0f0b57-1f0a-4a4c-9f37-3c9f0f9f0001",
            knowledgeId="0c34aec1-56b5-4e98-be31-76560d77b21d",
            state=ProfileState.READY,
            versionId="2f1a1c68-2a1b-4b5d-af48-4d0a1a0a0002",
            dimensions=[
                DimensionState(id=dimension_id, state=ProfileState.READY, total=0)
                for dimension_id in DIMENSION_ORDER
            ],
        )
