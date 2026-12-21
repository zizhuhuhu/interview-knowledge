"""v2 contract: five articles, one comparison list, closed claim references."""

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.learning_payloads import UnsupportedSchema, detect, is_v2, parse
from app.learning_schemas import LearningPayload
from app.learning_v2 import (
    ArticleDimension,
    ComparisonDimension,
    LearningPayloadV2,
    Presentation,
)

FIXTURES = Path(__file__).parent / "fixtures" / "learning"
V2 = FIXTURES / "arraylist_v2.json"
V1 = FIXTURES / "arraylist.json"


def load_v2():
    return json.loads(V2.read_text(encoding="utf-8"))


def parse_v2():
    return LearningPayloadV2.model_validate(load_v2())


def dimension(payload, dimension_id):
    return next(item for item in payload["dimensions"] if item["id"] == dimension_id)


def test_fixture_is_five_articles_and_one_comparison_list():
    payload = parse_v2()
    assert isinstance(payload, LearningPayloadV2)
    assert [item.id.value for item in payload.dimensions] == [
        "basics",
        "mechanism",
        "practice",
        "comparison",
        "prerequisites",
        "advanced",
    ]
    presentations = [item.presentation for item in payload.dimensions]
    assert presentations.count(Presentation.COMPARISONS) == 1
    assert presentations.count(Presentation.ARTICLE) == 5
    comparison = payload.dimensions[3]
    assert isinstance(comparison, ComparisonDimension)
    assert [entry.peer.name for entry in comparison.items] == [
        "LinkedList",
        "CopyOnWriteArrayList",
    ]
    assert [entry.priority.value for entry in comparison.items] == ["CORE", "CORE"]


def test_articles_are_whole_pieces_not_item_bags():
    payload = parse_v2()
    mechanism = payload.dimensions[1]
    assert isinstance(mechanism, ArticleDimension)
    article = mechanism.article
    assert article is not None
    assert article.title == "ArrayList 的工作原理"
    assert len(article.interviewAnswer.text) > 60
    assert [section.objectiveKey for section in article.sections] == [
        "arraylist.storage",
        "arraylist.capacity-growth",
        "arraylist.middle-mutation",
    ]
    assert article.sections[1].codeExamples[0].language == "java"
    assert article.sections[1].codeExamples[0].version == "java21"
    practice = payload.dimensions[2]
    assert practice.state.value == "UNAVAILABLE"
    assert practice.article is None


def test_claims_close_over_declared_evidence():
    payload = parse_v2()
    evidence = {item.id for item in payload.evidence}
    for dimension in payload.dimensions:
        if isinstance(dimension, ComparisonDimension):
            for entry in dimension.items:
                for claim in entry.claims:
                    assert set(claim.supportIds + claim.contextIds) <= evidence
        elif dimension.article is not None:
            for claim in dimension.article.claims:
                assert set(claim.supportIds + claim.contextIds) <= evidence


def test_v1_payload_still_parses():
    raw = json.loads(V1.read_text(encoding="utf-8"))
    payload = parse(raw)
    assert isinstance(payload, LearningPayload)
    assert detect(raw) == "learning.v1"
    assert is_v2(raw) is False


def test_v2_payload_is_detected():
    raw = load_v2()
    assert detect(raw) == "learning.v2"
    assert is_v2(raw) is True
    assert isinstance(parse(raw), LearningPayloadV2)


def test_unknown_schema_is_rejected():
    raw = load_v2()
    raw["schemaVersion"] = "learning.v3"
    with pytest.raises(UnsupportedSchema):
        parse(raw)


def test_article_dimension_cannot_carry_items():
    raw = load_v2()
    dimension(raw, "basics")["items"] = []
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_ready_comparison_needs_entries_and_only_one_comparison():
    raw = load_v2()
    dimension(raw, "comparison")["items"] = []
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)

    raw = load_v2()
    dimension(raw, "prerequisites")["presentation"] = "COMPARISONS"
    dimension(raw, "prerequisites")["items"] = []
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_ready_article_requires_an_article_body():
    raw = load_v2()
    dimension(raw, "practice")["state"] = "READY"
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_article_id_must_match_its_dimension():
    raw = load_v2()
    dimension(raw, "basics")["article"]["id"] = "other"
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_section_claims_must_exist_and_be_unique():
    raw = load_v2()
    dimension(raw, "mechanism")["article"]["sections"][0]["claimIds"].append("ghost")
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)

    raw = load_v2()
    dimension(raw, "mechanism")["article"]["claims"].append(
        copy.deepcopy(dimension(raw, "mechanism")["article"]["claims"][0])
    )
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_objective_keys_are_unique_and_stable():
    raw = load_v2()
    sections = dimension(raw, "mechanism")["article"]["sections"]
    sections[1]["objectiveKey"] = sections[0]["objectiveKey"]
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)

    raw = load_v2()
    dimension(raw, "mechanism")["article"]["sections"][0]["objectiveKey"] = "Array List Storage"
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_dimension_order_and_count_are_fixed():
    raw = load_v2()
    raw["dimensions"][0], raw["dimensions"][1] = raw["dimensions"][1], raw["dimensions"][0]
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_a_comparison_cannot_compare_the_center_with_itself():
    raw = load_v2()
    dimension(raw, "comparison")["items"][0]["peer"]["semanticKey"] = "java:java.util.arraylist"
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_document_claim_requires_document_evidence():
    raw = load_v2()
    claim = dimension(raw, "mechanism")["article"]["claims"][0]
    claim["supportIds"] = ["e-ref"]
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)

    raw = load_v2()
    claim = dimension(raw, "mechanism")["article"]["claims"][0]
    claim["supportIds"] = []
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)


def test_comparison_rows_cannot_compare_a_claim_with_itself():
    raw = load_v2()
    row = dimension(raw, "comparison")["items"][0]["rows"][0]
    row["rightClaimId"] = row["leftClaimId"]
    with pytest.raises(ValidationError):
        LearningPayloadV2.model_validate(raw)
