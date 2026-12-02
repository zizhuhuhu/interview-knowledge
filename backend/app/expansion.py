"""Semantic expansion: from core concepts, one hop at a time.

Chunk extraction only records relations stated inside one chunk, which leaves
peripheral concepts stranded. This stage starts from the highest-importance
concepts and asks the model which other extracted concepts they relate to, then
repeats from whatever it discovered, so the result has layers.

These relations are inferred from concept definitions rather than quoted from a
sentence. They are stored with ``origin=EXPAND``, carry the level they came from,
and the review UI keeps them apart from text-backed relations; bulk approval
skips them so each one needs its own decision.
"""

from dataclasses import dataclass, field

from app.extraction import _clean, _norm
from app.graph import TYPES
from app.llm import ChatModel, ModelOutputError, ModelUnavailable
from app.models import Document, KnowledgeCandidate

SYSTEM_PROMPT = """你是计算机领域知识图谱助手，正在为校招面试知识库补全知识点之间的关联。
下面给出【起点知识点】、【全部知识点】及其一句话定义、以及【已知关系】。
只输出一个 json 对象：{"relations":[{"from":"","to":"","type":"IS_A","explanation":""}]}

规则：
1. from 必须是【起点知识点】中的一个，to 必须是【全部知识点】中的一个。
2. type 只能是 IS_A、PART_OF、USES、REQUIRES、CONTRASTS_WITH。
3. 只输出你确信存在的技术关系，不要为了凑数而输出；不确定就不输出。
4. explanation 用一句话说明为什么，不超过 60 字。
5. 不要输出自环，也不要重复【已知关系】里已有的组合。
6. 最多输出 {limit} 条。"""


@dataclass
class ExpansionResult:
    relations: list[dict] = field(default_factory=list)
    levels: int = 0
    error: str | None = None


def signature(start: str, end: str, kind: str) -> tuple[str, str, str]:
    """Dedupe key; CONTRASTS_WITH is symmetric so its endpoints are sorted."""
    left, right = _norm(start), _norm(end)
    if kind == "CONTRASTS_WITH" and right < left:
        left, right = right, left
    return (left, right, kind)


def _catalog(concepts: list[dict], limit: int = 300) -> str:
    return "\n".join(
        f"- {item['name']}：{_clean(item.get('summary'), 60)}"
        for item in concepts[:limit]
    )


def _known_text(relations: list[dict]) -> str:
    if not relations:
        return "（无）"
    return "\n".join(
        f"- {item['from']} -{item['type']}-> {item['to']}" for item in relations[:80]
    )


def build_prompt(
    sources: list[dict], concepts: list[dict], known: list[dict], limit: int
) -> str:
    return (
        "【起点知识点】\n"
        + "\n".join(f"- {item['name']}" for item in sources)
        + "\n\n【全部知识点】\n"
        + _catalog(concepts)
        + "\n\n【已知关系】\n"
        + _known_text(known)
        + f"\n\n最多输出 {limit} 条关系。"
    )


def pick_seeds(
    concepts: list[dict], seed_count: int, seed_importance: float
) -> list[dict]:
    ranked = sorted(concepts, key=lambda item: -item.get("importance", 0.0))
    seeds = [item for item in ranked if item.get("importance", 0.0) >= seed_importance]
    return (seeds or ranked)[:seed_count]


def _degree(relations: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in relations:
        for name in (item["from"], item["to"]):
            counts[name] = counts.get(name, 0) + 1
    return counts


def bridge_isolated(
    client: ChatModel,
    concepts: list[dict],
    relations: list[dict],
    *,
    max_sources: int = 40,
    max_relations: int = 60,
) -> list[dict]:
    """Second chance for concepts the outward pass never reached.

    Outward expansion only proposes relations from the current frontier, so a
    concept that no core point ever pointed at stays isolated. This pass asks the
    same question in the opposite direction: for the still-isolated concepts,
    which known concepts do they connect to?
    """
    degree = _degree(relations)
    isolated = [item for item in concepts if degree.get(item["name"], 0) == 0][
        :max_sources
    ]
    if not isolated:
        return []
    raw = client.complete_json(
        SYSTEM_PROMPT.replace("{limit}", str(max_relations)),
        build_prompt(isolated, concepts, relations, max_relations),
    )
    sources = {_norm(item["name"]) for item in isolated}
    by_name = {_norm(item["name"]): item for item in concepts}
    seen = {signature(item["from"], item["to"], item["type"]) for item in relations}
    accepted: list[dict] = []
    for item in raw.get("relations") or []:
        if not isinstance(item, dict) or len(accepted) >= max_relations:
            continue
        start = by_name.get(_norm(item.get("from")))
        end = by_name.get(_norm(item.get("to")))
        kind = _clean(item.get("type"), 20).upper()
        if not start or not end or start is end or kind not in TYPES:
            continue
        if _norm(start["name"]) not in sources:
            continue
        key = signature(start["name"], end["name"], kind)
        if key in seen:
            continue
        seen.add(key)
        accepted.append(
            {
                "from": start["name"],
                "to": end["name"],
                "type": kind,
                "explanation": _clean(item.get("explanation"), 400)
                or f"{start['name']} 与 {end['name']} 存在 {kind} 关联",
                "evidence": end.get("evidence") or [],
                "level": 1,
                "bridge": True,
            }
        )
    return accepted


def expand(
    client: ChatModel,
    concepts: list[dict],
    *,
    depth: int,
    seed_count: int,
    seed_importance: float,
    max_relations: int,
    existing: list[dict],
    on_level=None,
    bridge: bool = True,
) -> ExpansionResult:
    """Ask the model for relations from the current frontier, then move outward."""
    if not concepts:
        return ExpansionResult()
    seeds = pick_seeds(concepts, seed_count, seed_importance)
    by_name = {_norm(item["name"]): item for item in concepts}
    seen = {signature(item["from"], item["to"], item["type"]) for item in existing}
    accepted: list[dict] = []
    visited = {_norm(item["name"]) for item in seeds}
    frontier = seeds
    levels = 0
    error: str | None = None
    for level in range(1, depth + 1):
        if not frontier:
            break
        try:
            raw = client.complete_json(
                SYSTEM_PROMPT.replace("{limit}", str(max_relations)),
                build_prompt(frontier, concepts, existing + accepted, max_relations),
            )
        except (ModelUnavailable, ModelOutputError) as exc:
            error = f"扩展第 {level} 层失败：{exc}"
            break
        except Exception as exc:  # noqa: BLE001 - keep chunk results on any failure
            error = f"扩展第 {level} 层失败：{type(exc).__name__}"
            break
        levels = level
        sources = {_norm(item["name"]) for item in frontier}
        discovered: list[dict] = []
        for item in raw.get("relations") or []:
            if not isinstance(item, dict) or len(accepted) >= max_relations:
                continue
            start = by_name.get(_norm(item.get("from")))
            end = by_name.get(_norm(item.get("to")))
            kind = _clean(item.get("type"), 20).upper()
            if not start or not end or start is end or kind not in TYPES:
                continue
            if _norm(start["name"]) not in sources:
                continue
            key = signature(start["name"], end["name"], kind)
            if key in seen:
                continue
            seen.add(key)
            accepted.append(
                {
                    "from": start["name"],
                    "to": end["name"],
                    "type": kind,
                    "explanation": _clean(item.get("explanation"), 400)
                    or f"{start['name']} 与 {end['name']} 存在 {kind} 关联",
                    "evidence": end.get("evidence") or [],
                    "level": level,
                }
            )
            target = _norm(end["name"])
            if target not in visited:
                visited.add(target)
                discovered.append(end)
        if on_level:
            on_level(level, len(accepted))
        frontier = discovered
    if bridge:
        try:
            accepted.extend(bridge_isolated(client, concepts, existing + accepted))
        except (ModelUnavailable, ModelOutputError) as exc:
            if error is None:
                error = f"补充扩展失败：{exc}"
        except Exception as exc:  # noqa: BLE001 - never lose chunk results
            if error is None:
                error = f"补充扩展失败：{type(exc).__name__}"
    return ExpansionResult(relations=accepted, levels=levels, error=error)


def store_expansion(db, document: Document, relations: list[dict]) -> int:
    for relation in relations:
        db.add(
            KnowledgeCandidate(
                document_id=document.id,
                kind="RELATION",
                name=f"{relation['from']} → {relation['to']}",
                origin="EXPAND",
                level=relation.get("level", 1),
                payload={
                    key: value
                    for key, value in relation.items()
                    if key not in {"evidence", "level"}
                },
                evidence=relation.get("evidence") or [],
            )
        )
    return len(relations)
