"""v2 payloads are readable through the store without a model or a migration."""

import json
from pathlib import Path

import pytest

from app.learning_store import LearningConflict, dimension_detail, summary
from app.learning_v2 import LearningSummaryV2, Presentation
from app.models import LearningProfile, LearningVersion

FIXTURES = Path(__file__).parent / "fixtures" / "learning"
V2 = FIXTURES / "arraylist_v2.json"
V1 = FIXTURES / "arraylist.json"
KNOWLEDGE = "0c34aec1-56b5-4e98-be31-76560d77b21d"


def raw(path=V2):
    return json.loads(path.read_text(encoding="utf-8"))


class FakeSession:
    def __init__(self, *versions):
        self.versions = {version.id: version for version in versions}

    def get(self, model, identifier):
        if model is LearningVersion:
            return self.versions.get(identifier)
        return None


def version(schema="learning.v2", payload=None, version_id="v2", profile_id="p1"):
    return LearningVersion(
        id=version_id,
        profile_id=profile_id,
        input_hash="a" * 64,
        schema_version=schema,
        payload=payload if payload is not None else raw(),
        quality_report={},
    )


def profile(active="v2"):
    return LearningProfile(
        id="p1",
        knowledge_id=KNOWLEDGE,
        context_key="doc-1",
        document_id="doc-1",
        technology_version="java21",
        active_version_id=active,
        state="READY",
        manual_overrides={},
    )


def test_summary_reports_articles_and_comparison_peers():
    result = summary(FakeSession(version()), profile())
    assert isinstance(result, LearningSummaryV2)
    assert result.schemaVersion == "learning.v2"
    assert result.outlineVersionId == "outline-arraylist-1"
    assert [item.id.value for item in result.dimensions] == [
        "basics",
        "mechanism",
        "practice",
        "comparison",
        "prerequisites",
        "advanced",
    ]
    mechanism = result.dimensions[1]
    assert mechanism.presentation is Presentation.ARTICLE
    assert mechanism.title == "ArrayList 的工作原理"
    assert mechanism.total == 1
    assert mechanism.sections == 3
    comparison = result.dimensions[3]
    assert comparison.presentation is Presentation.COMPARISONS
    assert [entry.peer for entry in comparison.entries] == [
        "LinkedList",
        "CopyOnWriteArrayList",
    ]
    assert result.dimensions[2].total == 0
    # practice has no body, so the version is honestly PARTIAL rather than READY.
    assert result.state.value == "PARTIAL"


def test_summary_marks_a_changed_input_as_stale():
    result = summary(FakeSession(version()), profile(), expected_hash="b" * 64)
    assert result.freshness.value == "STALE"
    current = summary(FakeSession(version()), profile(), expected_hash="a" * 64)
    assert current.freshness.value == "CURRENT"


def test_dimension_detail_returns_the_whole_article_with_its_evidence():
    detail = dimension_detail(FakeSession(version()), profile(), "v2", "mechanism")
    assert detail.presentation is Presentation.ARTICLE
    assert detail.title == "ArrayList 的工作原理"
    assert detail.article is not None
    assert [section.objectiveKey for section in detail.article.sections] == [
        "arraylist.storage",
        "arraylist.capacity-growth",
        "arraylist.middle-mutation",
    ]
    assert {entry.id for entry in detail.evidence} == {"e-doc", "e-ref"}
    assert detail.items == []


def test_dimension_detail_returns_comparison_catalogue_and_empty_state():
    session = FakeSession(version())
    comparison = dimension_detail(session, profile(), "v2", "comparison")
    assert comparison.presentation is Presentation.COMPARISONS
    assert [entry.peer.name for entry in comparison.items] == [
        "LinkedList",
        "CopyOnWriteArrayList",
    ]
    assert comparison.article is None
    assert {entry.id for entry in comparison.evidence} == {"e-doc", "e-ref"}

    practice = dimension_detail(session, profile(), "v2", "practice")
    assert practice.article is None
    assert practice.items == []
    assert practice.state.value == "NOT_GENERATED"


def test_v1_versions_are_read_through_the_item_endpoint_only():
    session = FakeSession(version(schema="learning.v1", payload=raw(V1)))
    with pytest.raises(LearningConflict):
        dimension_detail(session, profile(), "v2", "mechanism")


def test_unknown_dimension_and_foreign_version_are_rejected():
    session = FakeSession(version())
    with pytest.raises(LearningConflict):
        dimension_detail(session, profile(), "v2", "does-not-exist")
    foreign = FakeSession(version(profile_id="p2"))
    with pytest.raises(LearningConflict):
        dimension_detail(foreign, profile(), "v2", "mechanism")


def test_comparison_leaf_uses_item_endpoint_without_v1_validation():
    from app.learning_store import item_detail

    session = FakeSession(version())
    entry = raw()["dimensions"][3]["items"][0]
    result, dimension, evidence = item_detail(session, profile(), "v2", entry["id"])
    assert dimension == "comparison"
    assert result.comparison.peer.name == "LinkedList"
    assert result.bodyMarkdown == entry["interviewAnswer"]["text"]
    assert len(result.comparison.rows) > 0
