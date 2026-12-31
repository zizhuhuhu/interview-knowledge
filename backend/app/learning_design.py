"""Bounded lesson planning, separate from prose generation and fact extraction.

A missing source comparison is not evidence that there is nothing to compare.
The planner proposes teaching choices, never facts or new public graph nodes.
"""

from __future__ import annotations

import json

from pydantic import Field

from app.domain_mode import is_math_domain
from app.learning_policy import Recommendation, normalize_key
from app.learning_schemas import RelatedConcept, Strict

PLAN_VERSION = "lesson-design.v1"
RELATIONS = {"ALTERNATIVE", "CONFUSABLE", "IMPLEMENTATION_VARIANT"}
DIMENSIONS = {"basics", "mechanism", "practice", "prerequisites", "advanced"}

SYSTEM = """你是校招面试课程设计者，只输出 JSON，不写文章。
先判断当前概念解决什么问题，再找值得比较的对象。不能因为同章出现、有依赖、组成或调用关系就比较。
comparisonCandidates 最多4项，每项：semanticKey(必须为 域:英文短横线键 如 spring:simple-key-generator)、name、relation、sharedProblem(至少6字)、distinction(至少6字)、axes(2-4项)。
relation 只能为 ALTERNATIVE(同一任务的备选方案)、CONFUSABLE(容易混淆的同层概念)、IMPLEMENTATION_VARIANT(同一模式的实现方式)。
比较对象可超出文档。没有合适对象可为空，但必须在 noComparisonReason 用至少12个字说明原因。不要把所有概念一律硬凑两项。
relatedConcepts 最多4项：semanticKey、dimension、reason。只能从给定文档目录选择：它必须值得独立面试提问、能够单独学习，且对当前维度有实质作用。
参数、单个步骤、例子、代码行继续写进文章，不独立成节点；父子关系不等于同层比较关系。
单例模式应比较饿汉、懒汉/DCL、静态内部类、枚举等实现方式；协程可与线程比较，但不能把协程等同于Java虚拟线程。
异步编排、线程池执行、Spring @Async处于不同层次，可以比较编程方式、结果组合、执行资源、异常处理，必须明确不是互斥替代。
JSON: {"comparisonCandidates":[],"relatedConcepts":[],"noComparisonReason":""}。"""

MATH_SYSTEM = """你是高等数学课程设计者，只输出 JSON，不写文章。
先判断当前数学概念、定理或方法解决什么核心问题，再找值得同层对比辨析的对象。不能因为同章出现、存在前提依赖或推导包含关系就硬凑对比。
comparisonCandidates 最多4项，每项：semanticKey(必须为 math:英文短横线键 如 math:cauchy-mean-value-theorem)、name、relation、sharedProblem(至少6字)、distinction(至少6字)、axes(2-4项)。
relation 只能为 ALTERNATIVE(解决同一计算/判别问题的并列方法，如比值审敛法与根值审敛法)、CONFUSABLE(容易混淆的同层数学概念，如偏导数与全微分、第一类与第二类曲线积分)、IMPLEMENTATION_VARIANT(同一理论的不同形式或推广，如拉格朗日中值定理与柯西中值定理)。
比较对象可超出文档。没有合适对象可为空，但必须在 noComparisonReason 用至少12个字说明原因。
relatedConcepts 最多4项：semanticKey、dimension、reason。只能从给定文档目录选择，必须是对理解当前维度有实质支撑的数学概念/定理。
JSON: {"comparisonCandidates":[],"relatedConcepts":[],"noComparisonReason":""}。"""


class LessonPlan(Strict):
    comparisons: list[Recommendation] = Field(default_factory=list)
    related: dict[str, list[RelatedConcept]] = Field(default_factory=dict)
    no_comparison_reason: str = ""


def validate_plan(raw: dict, context, concepts: list[dict]) -> LessonPlan:
    """Only admit bounded semantic choices; resolve node IDs on the server."""
    catalogue = {
        normalize_key(n["semanticKey"]): n for n in concepts if n.get("semanticKey")
    }
    by_name = {
        str(n.get("name") or "").strip().lower(): n
        for n in concepts
        if n.get("semanticKey") and n.get("name")
    }
    center_key = normalize_key(context.center_semantic_key)
    center_domain = center_key.split(":", 1)[0] if ":" in center_key else "concept"
    comparisons = []
    seen = {center_key}
    raw_candidates = raw.get("comparisonCandidates", [])
    if not isinstance(raw_candidates, list):
        raw_candidates = []
    for item in raw_candidates[:8]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        key = normalize_key(str(item.get("semanticKey", "")))
        if key and ":" not in key:
            matched_by_name = by_name.get(name.lower()) if name else None
            if matched_by_name:
                key = normalize_key(str(matched_by_name["semanticKey"]))
            else:
                key = f"{center_domain}:{key}"
        elif not key and name:
            matched_by_name = by_name.get(name.lower())
            if matched_by_name:
                key = normalize_key(str(matched_by_name["semanticKey"]))
        relation = str(item.get("relation", "")).strip().upper()
        axes = [
            str(axis).strip()[:100]
            for axis in item.get("axes", [])
            if str(axis).strip()
        ]
        if (
            not key
            or ":" not in key
            or key in seen
            or not name
            or len(name) > 100
            or relation not in RELATIONS
            or len(str(item.get("sharedProblem", "")).strip()) < 6
            or len(str(item.get("distinction", "")).strip()) < 6
            or len(axes) < 2
        ):
            continue
        node = catalogue.get(key)
        seen.add(key)
        comparisons.append(
            Recommendation(
                semantic_key=node["semanticKey"] if node else key,
                name=node["name"] if node else name,
                priority="CORE" if len(comparisons) < 2 else "SUPPLEMENTARY",
                reason_codes=("SEMANTIC_LESSON_PLAN", relation),
                axes=tuple(axes[:4]),
                matched=False,
            )
        )
        if len(comparisons) == 4:
            break
    related = {}
    seen = {normalize_key(context.center_semantic_key)}
    for item in raw.get("relatedConcepts", [])[:8]:
        if not isinstance(item, dict):
            continue
        key = normalize_key(str(item.get("semanticKey", "")))
        node = catalogue.get(key)
        dimension = item.get("dimension")
        if (
            not node
            or not node.get("id")
            or key in seen
            or dimension not in DIMENSIONS
            or len(str(item.get("reason", "")).strip()) < 6
        ):
            continue
        seen.add(key)
        related.setdefault(dimension, []).append(
            RelatedConcept(
                semanticKey=node["semanticKey"],
                name=node["name"],
                knowledgeId=node["id"],
            )
        )
        if len(seen) >= 5:
            break
    reason = str(raw.get("noComparisonReason", "")).strip()[:500]
    if not comparisons and len(reason) < 8:
        if raw_candidates or reason:
            reason = reason or "该知识点属于具体组件或接口细节，暂未匹配到严格同层互斥比较对象。"
        else:
            raise ValueError("课程规划没有有效比较对象，也没有说明不比较的原因")
    return LessonPlan(
        comparisons=comparisons, related=related, no_comparison_reason=reason
    )


def plan_lesson(model, context, concepts: list[dict]) -> LessonPlan:
    system = (
        MATH_SYSTEM
        if is_math_domain(
            name=getattr(context, "document_name", ""),
            scope=getattr(context, "document_scope", ""),
            semantic_key=getattr(context, "center_semantic_key", ""),
            text=getattr(context, "document_text", "")[:2000],
        )
        else SYSTEM
    )
    prompt = json.dumps(
        {
            "center": {
                "name": context.center_name,
                "semanticKey": context.center_semantic_key,
                "summary": context.summary,
                "topic": context.topic,
            },
            "existingPeers": [item.name for item in context.recommendations],
            "documentConcepts": [
                {"semanticKey": n["semanticKey"], "name": n["name"]}
                for n in concepts[:200]
            ],
            "sourceContext": context.document_text[:6000],
        },
        ensure_ascii=False,
    )
    return validate_plan(model.complete_json(system, prompt), context, concepts)
