from types import SimpleNamespace

import pytest

from app.learning_design import validate_plan
from app.learning_policy import load_policies, policy_fingerprint, recommend
from app.learning_schemas import RelatedConcept
from app.learning_links import attach_links


def test_local_definitions_use_brief_mode_but_parent_topics_keep_dimensions():
    from app.learning_granularity import brief_unit
    parent = dict(unitId="jmm", kind="SUBJECT")
    child = dict(unitId="main-memory", parentUnitId="jmm", kind="SUBJECT", dimensionId="basics")
    assert brief_unit(child, [parent, child])
    assert not brief_unit(parent, [parent, child])
    assert not brief_unit(dict(unitId="cas", kind="SUBJECT", dimensionId="practice"), [])


def test_brief_generation_does_not_require_five_articles(api, monkeypatch):
    import app.learning_generator_v2 as module
    from tests.test_learning_generation_v2 import context_of, FakeGraph, FakeModel
    context_of(api)
    _, db, settings = api
    layout = {"units": [
        dict(unitId="jmm",kind="SUBJECT",title="JMM",subjectKnowledgeId="parent",subjectKey="java:jmm"),
        dict(unitId="main",kind="SUBJECT",title="主内存",subjectKnowledgeId="k-arraylist",subjectKey="java:jmm.main-memory",parentUnitId="jmm",dimensionId="basics"),
    ]}
    monkeypatch.setattr(module, "teaching_layout", lambda *args: layout)
    model = FakeModel([{"text":"主内存是 Java 内存模型中保存共享变量的抽象区域，并不对应某块独立的物理内存。"}])
    generator = module.LearningGeneratorV2(model, db, FakeGraph(), settings)
    result = generator.generate(dict(id="k-arraylist",name="主内存",semanticKey="java:jmm.main-memory"), document_id="doc-v2gen",technology_version="java21")
    assert model.calls == 1
    assert sum(bool(getattr(d, "article", None)) for d in result.dimensions) == 1
    assert generator.last_report['readingMode'] == 'BRIEF'


def test_interview_peers_do_not_depend_on_source_comparison_headings():
    policy = load_policies()
    cases = {
        "java:coroutine": ("协程", "线程"),
        "java:weakreference": ("弱引用", "强引用"),
        "java:completablefuture": (
            "CompletableFuture",
            "ExecutorService.submit / Future",
        ),
        "design-pattern:singleton": ("单例模式", "饿汉式单例"),
    }
    for key, (name, first) in cases.items():
        peers = recommend(policy, center_key=key, center_name=name)
        assert peers[0].name == first
        assert sum(p.priority == "CORE" for p in peers) <= 2
    assert "Spring @Async" in [
        p.name
        for p in recommend(policy, center_key="java:completablefuture", center_name="")
    ]


def test_semantic_plan_accepts_same_problem_and_rejects_implementation_dependency():
    context = SimpleNamespace(center_semantic_key="java:example")
    raw = {
        "comparisonCandidates": [
            dict(
                semanticKey="java:alternative",
                name="另一方案",
                relation="ALTERNATIVE",
                sharedProblem="都用于完成相同业务任务",
                distinction="不同执行和资源管理方式",
                axes=["执行模型", "成本"],
            ),
            dict(
                semanticKey="java:internal",
                name="内部参数",
                relation="PART_OF",
                sharedProblem="都用于完成相同业务任务",
                distinction="不同执行和资源管理方式",
                axes=["执行模型", "成本"],
            ),
        ],
        "relatedConcepts": [
            dict(
                semanticKey="java:cas",
                dimension="practice",
                reason="可独立学习的原子更新机制",
            ),
            dict(
                semanticKey="java:missing",
                dimension="practice",
                reason="不存在的实体不能伪造图谱节点",
            ),
        ],
    }
    result = validate_plan(
        raw, context, [{"semanticKey": "java:cas", "id": "real-cas", "name": "CAS"}]
    )
    assert [p.name for p in result.comparisons] == ["另一方案"]
    assert [p.knowledgeId for p in result.related["practice"]] == ["real-cas"]


def test_empty_plan_requires_an_explicit_reason():
    context = SimpleNamespace(center_semantic_key="java:x")
    with pytest.raises(ValueError):
        validate_plan({}, context, [])
    assert not validate_plan(
        {"noComparisonReason": "该内容是内部参数，不适合独立同层对比"}, context, []
    ).comparisons


def test_policy_content_changes_invalidate_hash(tmp_path):
    file = tmp_path / "policy.json"
    file.write_text('{"a":1}')
    before = policy_fingerprint(tmp_path)
    file.write_text('{"a":2}')
    assert before != policy_fingerprint(tmp_path)


def test_article_links_keep_real_subjects_without_promoting_parameters(monkeypatch):
    import app.learning_links as module

    layout = {
        "units": [
            dict(
                kind="SUBJECT",
                unitId="lock",
                subjectKey="java:optimistic-lock",
                subjectKnowledgeId="lock",
                title="乐观锁",
            ),
            dict(
                kind="SUBJECT",
                unitId="cas",
                parentUnitId="lock",
                dimensionId="practice",
                subjectKey="java:cas",
                subjectKnowledgeId="cas",
                title="CAS",
            ),
            dict(
                kind="DETAIL",
                unitId="param",
                parentUnitId="lock",
                dimensionId="practice",
                detailKnowledgeId="param",
                title="内部参数",
            ),
        ]
    }
    monkeypatch.setattr(module, "teaching_layout", lambda *args: layout)
    from app.learning_v2 import DimensionSummaryV2, LearningSummaryV2
    from app.learning_schemas import DIMENSION_ORDER

    dimensions = [
        DimensionSummaryV2(
            id=d,
            presentation="ARTICLE" if d != "comparison" else "COMPARISONS",
            state="READY",
        )
        for d in DIMENSION_ORDER
    ]
    dimensions[2] = dimensions[2].model_copy(
        update={
            "relatedConcepts": [
                RelatedConcept(
                    semanticKey="java:foreign", name="外部", knowledgeId="outside"
                )
            ]
        }
    )
    summary = LearningSummaryV2(
        profileId="p", knowledgeId="lock", state="READY", dimensions=dimensions
    )
    result = attach_links(
        summary,
        None,
        None,
        SimpleNamespace(knowledge_ids=["lock", "cas", "param"]),
        None,
    )
    assert [(c.name, c.knowledgeId) for c in result.dimensions[2].relatedConcepts] == [
        ("CAS", "cas")
    ]
