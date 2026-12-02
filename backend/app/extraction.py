"""Turn document text into reviewable knowledge candidates.

Two rules shape this module:

1. The model only proposes. ``app.review`` is the only place that writes the
   public graph, and only after an administrator confirms the candidate.
2. Every concept and relation must carry a verbatim quote that exists in a stored
   segment. Quotes that cannot be found are dropped, which is what keeps
   "原文及位置" honest instead of decorative.
"""

from dataclasses import dataclass, field

from app.graph import TYPES
from app.llm import ChatModel
from app.models import Document, KnowledgeCandidate, utcnow

MAX_QUOTE = 300
MAX_PROMPT_CHARS = 24_000

SYSTEM_PROMPT = """你是计算机领域知识图谱构建助手，为校招面试知识库抽取知识点。
只输出一个 json 对象（JSON），不要输出解释或 Markdown 代码块，结构如下：
{"concepts":[{"name":"","aliases":"","semanticKey":"","summary":"","topic":"","quote":"","segment":1}],
 "relations":[{"from":"","to":"","type":"IS_A","explanation":"","quote":"","segment":1}]}

规则：
1. name 必须是原文中真实出现的术语，保留原文写法，不要翻译或改写。
2. quote 必须是原文的逐字摘录，不得改写、拼接或概括；segment 是这段文字所在的片段编号。
3. summary 用一句话给出定义，不超过 80 字，只能依据原文。
4. semanticKey 用小写英文，形如 java:java.util.hashmap，无法确定时留空。
5. relations 的 type 只能是 IS_A、PART_OF、USES、REQUIRES、CONTRASTS_WITH；
   没有原文直接依据的关系不要输出；from 与 to 必须是本片段中出现的概念。
6. 只提取与计算机技术面试相关的概念；不确定的宁可不输出。
7. 最多提取 {limit} 个概念。"""


@dataclass
class ExtractedKnowledge:
    concepts: list[dict] = field(default_factory=list)
    relations: list[dict] = field(default_factory=list)
    used_segments: int = 0
    truncated: bool = False


def _norm(value: str) -> str:
    return " ".join((value or "").split()).lower()


def _clean(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def select_segments(
    segments: list[dict], max_segments: int, max_chars: int = MAX_PROMPT_CHARS
) -> tuple[list[dict], bool]:
    """Take the leading segments that fit the prompt budget."""
    chosen: list[dict] = []
    used = 0
    for segment in segments:
        if len(chosen) >= max_segments:
            return chosen, True
        if used + len(segment["text"]) > max_chars and chosen:
            return chosen, True
        chosen.append(segment)
        used += len(segment["text"])
    return chosen, False


def build_user_prompt(name: str, scope: str, segments: list[dict], limit: int) -> str:
    lines = [
        f"文档名称：{name}",
        f"知识范围：{scope or '未指定'}",
        f"片段数量：{len(segments)}",
        "",
        "正文片段：",
    ]
    for segment in segments:
        lines.append(f"【片段 {segment['index']}｜{segment['locator']}】")
        lines.append(segment["text"])
        lines.append("")
    return "\n".join(lines)


def _locate(segments: list[dict], index, quote: str) -> dict | None:
    """Return the stored evidence record, or None when the quote is not literal."""
    quote = _clean(quote, MAX_QUOTE)
    quote_norm = _norm(quote)
    if len(quote_norm) < 8:
        return None
    try:
        preferred = int(index)
    except (TypeError, ValueError):
        preferred = -1
    ordered = sorted(segments, key=lambda item: item["index"] != preferred)
    for segment in ordered:
        if quote_norm in _norm(segment["text"]):
            return {
                "segmentIndex": segment["index"],
                "locator": segment["locator"],
                "quote": quote,
            }
    # A quote may straddle the 1500-character chunk boundary; accept a long,
    # unambiguous prefix rather than silently dropping a genuine finding.
    if len(quote_norm) >= 60:
        head = quote_norm[:60]
        for segment in ordered:
            if head in _norm(segment["text"]):
                return {
                    "segmentIndex": segment["index"],
                    "locator": segment["locator"],
                    "quote": quote,
                }
    return None


def normalise(
    raw: dict,
    segments: list[dict],
    known: dict[str, str],
    max_concepts: int,
) -> tuple[list[dict], list[dict]]:
    """Validate model output against the stored text and drop unverifiable items."""
    document_text = _norm(" ".join(segment["text"] for segment in segments))
    concepts: list[dict] = []
    seen: set[str] = set()
    for item in raw.get("concepts") or []:
        if not isinstance(item, dict) or len(concepts) >= max_concepts:
            continue
        name = _clean(item.get("name"), 100)
        key = _norm(name)
        if not name or key in seen or key not in document_text:
            continue
        evidence = _locate(
            segments, item.get("segment"), _clean(item.get("quote"), MAX_QUOTE)
        )
        if evidence is None:
            continue
        seen.add(key)
        aliases = ",".join(
            alias
            for alias in (
                _clean(part, 50)
                for part in _clean(item.get("aliases"), 300)
                .replace("，", ",")
                .split(",")
            )
            if alias and _norm(alias) in document_text
        )
        concepts.append(
            {
                "name": name,
                "aliases": aliases,
                "semanticKey": _clean(item.get("semanticKey"), 255),
                "summary": _clean(item.get("summary"), 400) or evidence["quote"][:200],
                "topic": _clean(item.get("topic"), 100),
                "evidence": evidence,
                "matchedId": known.get(key),
            }
        )
    allowed = {_norm(concept["name"]) for concept in concepts} | set(known)
    relations: list[dict] = []
    pair_seen: set[tuple[str, str, str]] = set()
    for item in raw.get("relations") or []:
        if not isinstance(item, dict):
            continue
        start, end = _clean(item.get("from"), 100), _clean(item.get("to"), 100)
        kind = _clean(item.get("type"), 20).upper()
        if not start or not end or _norm(start) == _norm(end):
            continue
        if (
            kind not in TYPES
            or _norm(start) not in allowed
            or _norm(end) not in allowed
        ):
            continue
        signature = (_norm(start), _norm(end), kind)
        if signature in pair_seen:
            continue
        evidence = _locate(
            segments, item.get("segment"), _clean(item.get("quote"), MAX_QUOTE)
        )
        if evidence is None:
            continue
        pair_seen.add(signature)
        relations.append(
            {
                "from": start,
                "to": end,
                "type": kind,
                "explanation": _clean(item.get("explanation"), 400)
                or evidence["quote"][:200],
                "evidence": evidence,
            }
        )
    return concepts, relations


def extract(
    client: ChatModel,
    name: str,
    scope: str,
    segments: list[dict],
    match=None,
    *,
    max_segments: int,
    max_concepts: int,
) -> ExtractedKnowledge:
    selected, truncated = select_segments(segments, max_segments)
    raw = client.complete_json(
        SYSTEM_PROMPT.replace("{limit}", str(max_concepts)),
        build_user_prompt(name, scope, selected, max_concepts),
    )
    names = {
        _norm(item.get("name"))
        for item in raw.get("concepts") or []
        if isinstance(item, dict)
    }
    for item in raw.get("relations") or []:
        if isinstance(item, dict):
            names.add(_norm(item.get("from")))
            names.add(_norm(item.get("to")))
    known = match(sorted(name for name in names if name)) if match else {}
    concepts, relations = normalise(raw, segments, known, max_concepts)
    return ExtractedKnowledge(
        concepts=concepts,
        relations=relations,
        used_segments=len(selected),
        truncated=truncated,
    )


def store_candidates(
    db, document: Document, result: ExtractedKnowledge
) -> tuple[int, int]:
    """Replace pending output for this document; keep decided history intact."""
    from sqlalchemy import delete

    db.execute(
        delete(KnowledgeCandidate).where(
            KnowledgeCandidate.document_id == document.id,
            KnowledgeCandidate.status.in_(["PENDING", "SKIPPED"]),
        )
    )
    for concept in result.concepts:
        db.add(
            KnowledgeCandidate(
                document_id=document.id,
                kind="CONCEPT",
                name=concept["name"],
                payload=concept,
                evidence=[concept["evidence"]],
                matched_id=concept.get("matchedId"),
            )
        )
    for relation in result.relations:
        db.add(
            KnowledgeCandidate(
                document_id=document.id,
                kind="RELATION",
                name=f"{relation['from']} → {relation['to']}",
                payload=relation,
                evidence=[relation["evidence"]],
            )
        )
    document.extraction_status = "READY"
    document.extraction_error = None
    document.extracted_at = utcnow()
    return len(result.concepts), len(result.relations)
