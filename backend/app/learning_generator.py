"""Structured learning content generation (P2).

The model only writes dimensions and claims. Evidence is injected by the server
from the recalled document quotes and cached references, so a fabricated quote or
URL cannot reach the published payload.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import ValidationError

from app.learning_context import LearningContext, Quote, build_context
from app.learning_policy import Policy, load_policies, normalize_key
from app.learning_schemas import (
    DIMENSION_LIMITS,
    DIMENSION_ORDER,
    DIMENSION_TITLES,
    EvidenceKind,
    LearningPayload,
)
from app.models import Document
from app.reference_sources import FetchedReference, collect_references

SYSTEM_PROMPT = """你是计算机校招面试知识体系的教研编辑。你的任务是为一个知识中心概念编写六维学习内容。

硬性规则：
1. 只输出一个 JSON 对象，不要解释、不要 Markdown 代码块。
2. 六个维度必须全部出现且顺序固定：basics、mechanism、practice、comparison、prerequisites、advanced。
3. 每个维度的条目数不得超过给定上限；没有值得写的内容就留空数组，绝不凑数。
4. comparison 维度只能使用给定的比较对象（semanticKey 必须一致），不能自行新增对象；每条 comparison 条目必须带 comparison 块，且每行左右两个 claim 必须是不同 claim。比较条目至少 2 行，并尽量覆盖给定比较轴中的至少两项：访问与定位成本、修改成本、内存代价、线程或一致性语义、选型建议。
5. claims 只能引用给定的证据 id（ev-doc-* 或 ev-ref-*），不得编造 id。标注 DOCUMENT + VERIFIED_DOCUMENT 的结论，必须能在给定原文引用中找到依据。
6. 原文没讲、但理解该概念必要的内容，用 GENERATED + UNVERIFIED 补充，并在正文里写成通识判断（不要冒充原文结论）；如果连通识依据都没有，就不写。
7. 不写没有依据的绝对化性能结论（例如「LinkedList 增删一定比 ArrayList 快」「ArrayList 追加总是 O(1)」）；涉及版本差异时写清适用版本。
8. 教学正文用中文，200–600 字，先给结论再给要点；比较维度的正文必须回答「怎么选」。
9. comparison 行里的 leftClaimId / rightClaimId / decisionClaimIds 只能引用**本条目的 claims** 中已经出现的 id，绝不能引用其它条目的 claim id。
10. 不要输出 evidence 字段，服务端会注入；不要输出知识图谱 id。"""

DIMENSION_HINT = "、".join(
    f"{dimension.value}（{DIMENSION_TITLES[dimension]}，最多 {DIMENSION_LIMITS[dimension]} 条）"
    for dimension in DIMENSION_ORDER
)


@dataclass
class GenerationProblem(RuntimeError):
    messages: list[str]
    dimensions: tuple[str, ...] = ()

    def __str__(self) -> str:  # pragma: no cover - formatting only
        return "；".join(self.messages[:6])


class LearningGenerationError(RuntimeError):
    """Generation failed after the allowed repair attempt."""


def _format_peers(context: LearningContext) -> str:
    if not context.recommendations:
        return "（无固定策略对象，仅可对原文已出现的对象做比较，或留空 comparison）"
    lines = []
    for item in context.recommendations:
        axes = "、".join(item.axes) or "未指定"
        reasons = "、".join(item.reason_codes) or "GENERIC"
        lines.append(
            f"- {item.name}（semanticKey={item.semantic_key}，优先级={item.priority}，"
            f"理由={reasons}，建议比较维度={axes}）"
        )
    return "\n".join(lines)


def _format_sections(context: LearningContext) -> str:
    if not context.sections:
        return "（未召回原文小节）"
    blocks = []
    for index, section in enumerate(context.sections, start=1):
        blocks.append(f"### 原文小节 {index}｜{section.title}（{section.locator}）\n{section.text}")
    return "\n\n".join(blocks)


def _format_quotes(context: LearningContext) -> str:
    if not context.quotes:
        return "（无可引用原文）"
    return "\n".join(
        f"- {quote.id}（{quote.locator}）：{quote.text}" for quote in context.quotes
    )


def _format_references(references: list[FetchedReference]) -> str:
    if not references:
        return "（本次没有可用官方参考快照；只能使用原文与系统整理，不得声称官方已验证）"
    return "\n".join(
        f"- ev-ref-{index}｜{item.title}｜{item.url}\n  {item.text[:1200]}"
        for index, item in enumerate(references, start=1)
    )


def build_prompt(context: LearningContext, references: list[FetchedReference]) -> str:
    limits = "\n".join(
        f"- {dimension.value}: 最多 {DIMENSION_LIMITS[dimension]} 条"
        for dimension in DIMENSION_ORDER
    )
    return f"""# 中心概念
名称：{context.center_name}
semanticKey：{context.center_semantic_key}
主题：{context.topic}
技术版本：{context.technology_version}
原文摘要：{context.summary or "（无）"}

# 维度与上限
{DIMENSION_HINT}
{limits}

# 推荐比较对象（只能从这里选）
{_format_peers(context)}

# 原文小节（逐字，供理解与引用）
{_format_sections(context)}

# 可引用原文证据（id 必须原样使用）
{_format_quotes(context)}

# 官方参考快照（可用则引用 ev-ref-*）
{_format_references(references)}

# 输出 JSON 结构
{{
  "dimensions": [
    {{
      "id": "basics",
      "items": [
        {{
          "id": "短横线小写英文 id",
          "title": "条目标题",
          "summary": "一句结论",
          "priority": "CORE 或 SUPPLEMENTARY",
          "order": 0,
          "origins": ["DOCUMENT"],
          "reasonCodes": ["SOURCE_STARRED_QUESTION"],
          "relatedConcepts": [{{"semanticKey": "对应 semanticKey", "name": "名称"}}],
          "bodyMarkdown": "教学正文",
          "claims": [
            {{
              "id": "claim-id",
              "text": "一条可追溯结论",
              "origin": "DOCUMENT 或 REFERENCE 或 GENERATED",
              "supportIds": ["ev-doc-1"],
              "contextIds": [],
              "verification": "VERIFIED_DOCUMENT 或 VERIFIED_REFERENCE 或 UNVERIFIED",
              "applicableVersions": ["{context.technology_version}"]
            }}
          ],
          "comparison": null,
          "codeExamples": [],
          "caveats": ["易错点"]
        }}
      ]
    }},
    {{"id": "mechanism", "items": []}},
    {{"id": "practice", "items": []}},
    {{"id": "comparison", "items": []}},
    {{"id": "prerequisites", "items": []}},
    {{"id": "advanced", "items": []}}
  ]
}}

comparison 条目示例（仅对比维度使用）：
"comparison": {{
  "peer": {{"semanticKey": "peer-key", "name": "peer-name"}},
  "purpose": "比较目的",
  "rows": [{{"axis": "比较轴", "leftClaimId": "本概念 claim", "rightClaimId": "对比对象 claim", "decisionClaimIds": []}}]
}}
"""


def _evidence(context: LearningContext, references: list[FetchedReference]) -> list[dict]:
    evidence: list[dict] = []
    for quote in context.quotes:
        evidence.append(
            {
                "id": quote.id,
                "kind": EvidenceKind.DOCUMENT.value,
                "document": {
                    "documentId": context.document_id or "",
                    "segmentIndex": quote.segment_index,
                    "locator": quote.locator,
                    "quote": quote.text,
                    "textRevisionHash": "",
                },
            }
        )
    for index, item in enumerate(references, start=1):
        evidence.append(
            {
                "id": f"ev-ref-{index}",
                "kind": EvidenceKind.REFERENCE.value,
                "reference": {
                    "snapshotId": item.snapshot_id,
                    "url": item.url,
                    "title": item.title,
                    "version": item.version,
                    "contentHash": "",
                },
            }
        )
    return evidence


def _normalise_dimensions(raw: dict) -> list[dict]:
    """Force the fixed order and inject state/total the model never supplies."""

    supplied = {
        str(item.get("id")): item
        for item in (raw.get("dimensions") or [])
        if isinstance(item, dict)
    }
    normalised: list[dict] = []
    for dimension in DIMENSION_ORDER:
        source = supplied.get(dimension.value, {})
        items = [item for item in (source.get("items") or []) if isinstance(item, dict)]
        normalised.append(
            {
                "id": dimension.value,
                "state": "READY" if items else "NOT_GENERATED",
                "total": len(items),
                "items": items,
            }
        )
    return normalised


def _claim_ids(item: dict) -> set[str]:
    return {
        str(claim.get("id"))
        for claim in item.get("claims", [])
        if isinstance(claim, dict) and claim.get("id")
    }


def _clean_item(item: dict, allowed: set[str]) -> tuple[dict, dict]:
    """Deterministically repair an item instead of paying for a new generation."""

    notes = {"droppedRows": 0, "droppedConcepts": 0, "droppedComparison": 0}
    item["relatedConcepts"] = [
        concept
        for concept in item.get("relatedConcepts", [])
        if isinstance(concept, dict)
        and normalize_key(str(concept.get("semanticKey", ""))) in allowed
    ] or []
    ids = _claim_ids(item)
    comparison = item.get("comparison")
    if isinstance(comparison, dict):
        rows = []
        for row in comparison.get("rows", []):
            if not isinstance(row, dict):
                continue
            decision = [str(value) for value in row.get("decisionClaimIds", [])]
            if (
                str(row.get("leftClaimId")) in ids
                and str(row.get("rightClaimId")) in ids
                and all(value in ids for value in decision)
            ):
                rows.append(row)
            else:
                notes["droppedRows"] += 1
        comparison["rows"] = rows
        if not rows:
            notes["droppedComparison"] += 1
    return item, notes


def normalise_output(raw: dict, context: LearningContext) -> tuple[dict, dict]:
    """Prune what the DTO cannot express, then force the fixed dimension order.

    This turns the common model mistake (a comparison row citing another item's
    claim id) into a dropped row instead of a full regeneration.
    """

    allowed = {normalize_key(context.center_semantic_key)} | {
        normalize_key(item.semantic_key) for item in context.recommendations
    }
    totals = {"droppedRows": 0, "droppedConcepts": 0, "droppedComparison": 0, "droppedItems": 0}
    supplied: dict[str, dict] = {}
    for dimension in raw.get("dimensions") or []:
        if not isinstance(dimension, dict):
            continue
        dimension_id = str(dimension.get("id"))
        items: list[dict] = []
        for item in dimension.get("items") or []:
            if not isinstance(item, dict):
                continue
            cleaned, notes = _clean_item(item, allowed)
            for key, value in notes.items():
                totals[key] += value
            if dimension_id == "comparison":
                block = cleaned.get("comparison")
                if not isinstance(block, dict) or not block.get("rows"):
                    totals["droppedItems"] += 1
                    continue
            if dimension_id != "comparison" and isinstance(cleaned.get("comparison"), dict):
                cleaned["comparison"] = None
            items.append(cleaned)
        supplied[dimension_id] = {"id": dimension_id, "items": items}

    ordered = []
    for dimension in DIMENSION_ORDER:
        source = supplied.get(dimension.value, {"items": []})
        items = source.get("items", [])
        ordered.append(
            {
                "id": dimension.value,
                "state": "READY" if items else "NOT_GENERATED",
                "total": len(items),
                "items": items,
            }
        )
    return {"dimensions": ordered}, totals


def assemble(
    raw: dict,
    context: LearningContext,
    references: list[FetchedReference],
) -> LearningPayload:
    payload = {
        "schemaVersion": "learning.v1",
        "knowledgeId": context.knowledge_id,
        "centerSemanticKey": context.center_semantic_key,
        "technologyVersion": context.technology_version,
        "dimensions": _normalise_dimensions(raw),
        "evidence": _evidence(context, references),
    }
    return LearningPayload.model_validate(payload)


def build_payload(
    raw: dict,
    context: LearningContext,
    references: list[FetchedReference],
) -> tuple[LearningPayload, dict]:
    """Normalise first, then validate. Returns the payload plus salvage notes."""

    cleaned, notes = normalise_output(raw, context)
    product = {
        "schemaVersion": "learning.v1",
        "knowledgeId": context.knowledge_id,
        "centerSemanticKey": context.center_semantic_key,
        "technologyVersion": context.technology_version,
        "dimensions": cleaned["dimensions"],
        "evidence": _evidence(context, references),
    }
    return LearningPayload.model_validate(product), notes


def semantic_problems(payload: LearningPayload, context: LearningContext) -> list[str]:
    """Guards that the DTO cannot express: bounded peers and no self comparison."""

    allowed = {normalize_key(context.center_semantic_key)} | {
        normalize_key(item.semantic_key) for item in context.recommendations
    }
    problems: list[str] = []
    for dimension in payload.dimensions:
        for item in dimension.items:
            for concept in item.relatedConcepts:
                if normalize_key(concept.semanticKey) not in allowed:
                    problems.append(
                        f"{item.id}: relatedConcept {concept.name} 不在推荐对象内"
                    )
            if item.comparison is not None:
                peer = normalize_key(item.comparison.peer.semanticKey)
                if peer not in allowed or peer == normalize_key(context.center_semantic_key):
                    problems.append(
                        f"{item.id}: 比较对象 {item.comparison.peer.name} 不在推荐对象内"
                    )
    return problems


def missing_core_peers(payload: LearningPayload, context: LearningContext) -> list[str]:
    """A curated core comparison must exist; pruning must not silently drop it."""

    core = {
        normalize_key(item.semantic_key)
        for item in context.recommendations
        if item.priority == "CORE"
    }
    if not core:
        return []
    present = {
        normalize_key(item.comparison.peer.semanticKey)
        for dimension in payload.dimensions
        for item in dimension.items
        if item.comparison is not None
    }
    return sorted(core - present)


class LearningGenerator:
    """Production generator: recall → prompt → validate → one repair."""

    def __init__(self, model, database, graph, settings):
        self.model = model
        self.database = database
        self.graph = graph
        self.settings = settings
        self._policy: Policy | None = None
        self._calls = 0
        self.last_report: dict = {}

    @property
    def policy(self) -> Policy:
        if self._policy is None:
            self._policy = load_policies()
        return self._policy

    def _ask(self, prompt: str) -> dict:
        self._calls += 1
        return self.model.complete_json(SYSTEM_PROMPT, prompt)

    def generate(self, knowledge: dict, *, document_id, technology_version: str) -> LearningPayload:
        self._calls = 0
        self.last_report = {}
        with self.database.session_factory() as session:
            document = session.get(Document, document_id) if document_id else None
            context = build_context(
                knowledge=knowledge,
                document=document,
                graph=self.graph,
                policy=self.policy,
                technology_version=technology_version,
            )
            references: list[FetchedReference] = []
            if getattr(self.settings, "learning_reference_enabled", False):
                concept = self.policy.concept(
                    context.center_semantic_key, context.center_name
                )
                urls = [
                    (url, context.center_name)
                    for url in (concept.reference_urls if concept else ())
                ]
                references = collect_references(session, urls, version=technology_version)
                session.commit()

        prompt = build_prompt(context, references)
        raw = self._ask(prompt)
        notes: dict = {}
        try:
            payload, notes = build_payload(raw, context, references)
            problems = semantic_problems(payload, context)
            missing = missing_core_peers(payload, context)
            if missing:
                problems.append("缺少核心比较对象: " + ", ".join(missing))
            if problems:
                raise GenerationProblem(
                    problems, dimensions=("comparison",) if missing else ()
                )
            self.last_report = {
                "modelCalls": self._calls,
                "repaired": False,
                **notes,
            }
            return payload
        except (ValidationError, GenerationProblem) as first:
            payload, repair_notes = self._repair(
                prompt, raw, first, context, references
            )
            missing = missing_core_peers(payload, context)
            if missing:
                raise LearningGenerationError("核心比较对象缺失: " + ", ".join(missing))
            self.last_report = {
                "modelCalls": self._calls,
                "repaired": True,
                **{key: max(notes.get(key, 0), repair_notes.get(key, 0)) for key in repair_notes},
            }
            return payload

    @staticmethod
    def _failing_dimensions(error: Exception) -> list[str]:
        if isinstance(error, GenerationProblem):
            return list(error.dimensions)
        if not isinstance(error, ValidationError):
            return []
        found: list[str] = []
        for item in error.errors():
            location = list(item.get("loc", ()))
            if len(location) >= 2 and location[0] == "dimensions" and isinstance(location[1], int):
                index = location[1]
                if 0 <= index < len(DIMENSION_ORDER):
                    found.append(DIMENSION_ORDER[index].value)
        return sorted(set(found))

    def _repair(
        self,
        prompt: str,
        previous: dict,
        error: Exception,
        context: LearningContext,
        references: list[FetchedReference],
    ) -> tuple[LearningPayload, dict]:
        """Ask again for the broken dimensions only, then merge and re-validate."""

        if isinstance(error, ValidationError):
            details = [
                f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
                for item in error.errors()[:8]
            ]
        else:
            details = list(getattr(error, "messages", [str(error)]))[:8]

        targets = self._failing_dimensions(error)
        subset = [
            dimension
            for dimension in previous.get("dimensions", [])
            if isinstance(dimension, dict) and (not targets or str(dimension.get("id")) in targets)
        ]
        hints: list[str] = []
        for dimension in subset:
            for item in dimension.get("items", []):
                ids = [
                    str(claim.get("id"))
                    for claim in item.get("claims", [])
                    if isinstance(claim, dict) and claim.get("id")
                ]
                if ids:
                    hints.append(f"- {item.get('id')}: 本条目可用 claim id = {', '.join(ids)}")

        scope = (
            f"只重新输出这些维度：{'、'.join(targets)}；其它维度不要输出。"
            if targets
            else "重新输出完整 JSON。"
        )
        repair_prompt = (
            prompt
            + f"\n\n# 上一次输出未通过校验，{scope}\n"
            + "\n".join(f"- {message}" for message in details)
            + ("\n\n# 各条目实际拥有的 claim id（引用只能用这些）\n" + "\n".join(hints) if hints else "")
            + "\n\n上次输出（仅供修正参考）：\n"
            + json.dumps(subset or previous, ensure_ascii=False)[:4000]
        )
        fixed = self._ask(repair_prompt)

        merged_map: dict[str, dict] = {}
        for dimension in previous.get("dimensions", []):
            if isinstance(dimension, dict):
                merged_map[str(dimension.get("id"))] = dimension
        for dimension in fixed.get("dimensions", []):
            if isinstance(dimension, dict):
                merged_map[str(dimension.get("id"))] = dimension
        merged = {"dimensions": list(merged_map.values())}
        payload, notes = build_payload(merged, context, references)
        problems = semantic_problems(payload, context)
        if problems:
            raise LearningGenerationError("；".join(problems[:6]))
        return payload, notes


def context_for_prompt(
    *, knowledge: dict, document, graph, policy: Policy, technology_version: str
) -> tuple[LearningContext, str]:
    """Exposed for the diagnostics CLI: build context without calling a model."""

    context = build_context(
        knowledge=knowledge,
        document=document,
        graph=graph,
        policy=policy,
        technology_version=technology_version,
    )
    return context, build_prompt(context, [])


def quote_map(context: LearningContext) -> dict[str, Quote]:
    return context.quote_by_id()
