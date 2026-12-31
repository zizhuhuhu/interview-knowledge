"""Turn document text into validated knowledge candidates for graph ingestion.

Two rules shape this module:

1. Model output is normalized before it can reach the public graph.
2. Every extracted concept and relation must carry a verbatim quote that exists
   in a stored segment. Quotes that cannot be found are dropped, which keeps
   "原文及位置" grounded in the source document.
"""

from dataclasses import dataclass, field
import re

from app.comparison_evidence import comparison_groups, comparison_headings, explicit_comparison
from app.domain_mode import is_math_domain, repair_latex_control_chars
from app.graph import TYPES
from app.llm import ChatModel, ModelOutputError, ModelUnavailable
from app.models import Document, KnowledgeCandidate, utcnow
from app.outline import chapter_contexts, classify_concepts

MAX_QUOTE = 300

SYSTEM_PROMPT = """你是计算机领域知识图谱构建助手，为校招面试知识库抽取知识点。
只输出一个 json 对象（JSON），不要输出解释或 Markdown 代码块，结构如下：
{"concepts":[{"name":"","aliases":"","semanticKey":"","summary":"","topic":"","importance":0.0,"quote":"","segment":1}],
 "relations":[{"from":"","to":"","type":"IS_A","explanation":"","quote":"","segment":1}]}

规则：
1. name 必须是原文中真实出现的术语，保留原文写法，不要翻译或改写。
2. quote 必须是原文的逐字摘录，不超过 60 字，不得改写、拼接或概括；segment 是这段文字所在的片段编号。
3. summary 用一句话给出定义，不超过 80 字，只能依据原文。
4. semanticKey 用技术命名空间和小写英文，如 java:java.util.hashmap、mysql:replication、redis:replication，无法确定时留空。同名的不同概念分别命名，例如 Redis 的「集合」和「SET 命令」分别使用 redis:set 和 redis:set-command，关系端点也用能区分两者的名称。
5. importance 是 0 到 1 的重要度，按校招面试权重判断：被反复讲解、有独立定义、
   常被追问原理、有明确应用场景的给 0.7 以上；只是顺带提到的名词给 0.3 以下。
6. relations 的 type 只能是 IS_A、PART_OF、USES、REQUIRES、CONTRASTS_WITH：
   IS_A 表示一种/属于，PART_OF 表示组成部分，USES 表示使用了某机制或组件，
   REQUIRES 表示实现或运行依赖某个前置条件，CONTRASTS_WITH 表示原文直接比较两个有共同分析维度的概念。对比关系的引文需出现双方和明确的对比措辞。实现机制、组成部分和结果属性使用对应的关系类型。
7. 关系的 from 与 to 必须是原文中出现过的技术名词，可以不作为概念单独输出。
   原文出现「X 是 Y 的一种」「X 依赖 Y」「X 通过 Y 实现」「X 与 Y 的区别」这类
   明确表述时必须输出对应关系，不要因为两个词分处不同段落而省略。
8. 只提取与计算机技术面试相关的概念；不确定的宁可不输出。
9. 最多提取 {limit} 个概念。
10. 若提供文档主主题目录，topic 必须从目录中选择，不得把小节、问题、术语另建为同级主题。
    若未提供主主题目录，请归纳 3-6 个简短通用的技术专题作为 topic（如核心原理、构建与配置、存储与网络、编排与命令），保持各分块命名一致，不要使用问句、句子或代码注释作为 topic。
    保留有独立定义的概念及它们的联系；不要为增加数量拆出没有独立含义的零碎节点。
11. 原文明确说明组成关系时，PART_OF 的 from 是组成部分，to 是整体，引用能体现该归属的原句。
    实现中用到的机制使用 USES，依赖使用 REQUIRES。两个名词出现在同一个章节，只说明它们共享章节背景。"""

MATH_SYSTEM_PROMPT = """你是高等数学与大学数学知识图谱构建助手，为教学与学习知识库抽取数学知识点及逻辑关系。
只输出一个 json 对象（JSON），不要输出解释或 Markdown 代码块，结构如下：
{"concepts":[{"name":"","aliases":"","semanticKey":"","summary":"","topic":"","importance":0.0,"quote":"","segment":1}],
 "relations":[{"from":"","to":"","type":"IS_A","explanation":"","quote":"","segment":1}]}

规则：
1. name 必须是原文中真实出现的标准数学术语（定义、定理、公式、法则、判别法、核心方法或概念分类），保留原文规范中文/英文名称，不要把「例题」「证」「解」「引例」「习题」「性质1」这类无独立学科意义的标签抽成概念。
2. quote 必须是原文的逐字摘录，不超过 60 字，不得改写、拼接或概括；优先摘录包含定义/定理/关系的中文句子，若包含 LaTeX 公式请确保 JSON 反斜杠双写（如 \\lim、\\frac、\\to）；segment 是这段文字所在的片段编号。
3. summary 用一句话给出数学定义、定理结论或核心作用，不超过 80 字，只能依据原文。
4. semanticKey 用 math: 命名空间和小写英文短横线键，如 math:derivative、math:lagrange-mean-value-theorem、math:taylor-formula、math:green-theorem、math:integration-by-parts，无法确定时留空。同名不同义的概念分别命名。
5. importance 是 0 到 1 的重要度，按高等数学课程体系核心度判断：基础核心定义、主干定理、核心积分/微分公式与方法给 0.75 以上；重要性质、常用判别法与典型分类给 0.5–0.75；特例或辅助记号给 0.3–0.5。
6. relations 的 type 只能是 IS_A、PART_OF、USES、REQUIRES、CONTRASTS_WITH：
   IS_A 表示属于/特例（如「麦克劳林公式 IS_A 泰勒公式」「罗尔定理 IS_A 微分中值定理」），
   PART_OF 表示组成部分或构成要素（如「左导数 PART_OF 导数」「余项 PART_OF 泰勒公式」），
   USES 表示推导、证明或计算中使用的定理、公式或工具（如「洛必达法则 USES 导数」「格林公式 USES 二重积分」），
   REQUIRES 表示定理或性质成立的前提条件/逻辑依赖（如「可导 REQUIRES 连续」「微分中值定理 REQUIRES 闭区间连续」），
   CONTRASTS_WITH 表示原文直接对比辨析的两个同层数学概念、积分类型或审敛法（如「第一类曲线积分 CONTRASTS_WITH 第二类曲线积分」「绝对收敛 CONTRASTS_WITH 条件收敛」）。对比关系的引文需出现双方和明确的对比措辞。
7. 关系的 from 与 to 必须是原文中出现过的数学术语，可以不作为概念单独输出。原文出现明确定义归属、推导依赖、等价/充要条件或对比辨析时必须输出对应关系。
8. 只提取有独立数学意义的概念、定理、公式与方法；不确定的宁可不输出。
9. 最多提取 {limit} 个概念。
10. 若提供文档主主题目录，topic 必须从目录中选择，不得把小节、例题、术语另建为同级主题。
    若未提供主主题目录，请归纳 3-6 个简短通用的章节专题作为 topic，保持各分块命名一致。
11. 原文明确说明组成关系时，PART_OF 的 from 是组成部分，to 是整体；推导或计算用到的工具用 USES；成立前提或理论依赖用 REQUIRES。"""


@dataclass
class ExtractedKnowledge:
    concepts: list[dict] = field(default_factory=list)
    relations: list[dict] = field(default_factory=list)
    chunks: int = 0
    covered_segments: int = 0
    total_segments: int = 0
    error: str | None = None

    @property
    def truncated(self) -> bool:
        return self.covered_segments < self.total_segments


def _norm(value: str) -> str:
    return " ".join((value or "").split()).lower()


def _clean(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    repaired = repair_latex_control_chars(value)
    return " ".join(repaired.split())[:limit]


def _score(value) -> float:
    """Clamp a model-reported importance into 0..1; unusable input scores zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:  # NaN
        return 0.0
    return round(min(max(number, 0.0), 1.0), 3)


def plan_chunks(
    segments: list[dict],
    max_segments: int,
    max_chars: int,
    max_chunks: int,
) -> tuple[list[list[dict]], int]:
    """Split every segment into model-sized chunks; return (chunks, covered).

    Cost stays bounded by ``max_chunks`` on purpose. A document larger than that
    is processed up to the bound and the uncovered tail is reported, instead of
    silently disappearing as it used to.
    """
    chunks: list[list[dict]] = []
    current: list[dict] = []
    used = 0
    for segment in segments:
        if len(chunks) >= max_chunks:
            break
        size = len(segment["text"])
        if current and (len(current) >= max_segments or used + size > max_chars):
            chunks.append(current)
            current, used = [], 0
            if len(chunks) >= max_chunks:
                break
        current.append(segment)
        used += size
    if current and len(chunks) < max_chunks:
        chunks.append(current)
    return chunks, sum(len(chunk) for chunk in chunks)


def merge(concepts: list[dict], relations: list[dict]) -> tuple[list[dict], list[dict]]:
    """Fold per-chunk output into one result: one concept, all of its evidence."""
    merged: list[dict] = []
    by_name: dict[str, dict] = {}
    for concept in concepts:
        key = _norm(concept["name"])
        existing = by_name.get(key)
        if existing is None:
            by_name[key] = concept
            merged.append(concept)
            continue
        for evidence in concept["evidence"]:
            if evidence not in existing["evidence"]:
                existing["evidence"].append(evidence)
        if not existing.get("summary") and concept.get("summary"):
            existing["summary"] = concept["summary"]
        if not existing.get("aliases") and concept.get("aliases"):
            existing["aliases"] = concept["aliases"]
        existing["importance"] = max(
            existing.get("importance", 0.0), concept.get("importance", 0.0)
        )
    merged.sort(key=lambda item: (-item.get("importance", 0.0), item["name"]))
    seen: set[tuple[str, str, str]] = set()
    unique_relations: list[dict] = []
    for relation in relations:
        signature = (_norm(relation["from"]), _norm(relation["to"]), relation["type"])
        if signature in seen:
            continue
        seen.add(signature)
        unique_relations.append(relation)
    return merged, unique_relations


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
        if segment.get("chapter"):
            lines.append(f"所属主主题：{segment['chapter']}")
        lines.append(segment["text"])
        lines.append("")
    return "\n".join(lines)


_LATEX_DECORATION_RE = re.compile(
    r"\\(?:displaystyle|textstyle|scriptstyle|scriptscriptstyle|left|right|quad|qquad|[,;!])\b"
)


def _loose_math(value: str) -> str:
    """Strip LaTeX display macros, delimiters, backslashes and spaces for quote matching."""
    cleaned = _LATEX_DECORATION_RE.sub("", value)
    cleaned = cleaned.replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac")
    return re.sub(r"[\s$\\{}]+", "", cleaned).lower()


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
    # LaTeX quotes sometimes differ only in whitespace around `$` or escaping.
    # Match loosely against the segment, then return a verbatim slice from it.
    if "$" in quote or "\\" in quote:
        loose_quote = _loose_math(quote)
        if len(loose_quote) >= 8:
            for segment in ordered:
                if loose_quote in _loose_math(segment["text"]):
                    source_line = next(
                        (
                            line.strip()
                            for line in segment["text"].splitlines()
                            if loose_quote[:16] in _loose_math(line)
                        ),
                        "",
                    )
                    return {
                        "segmentIndex": segment["index"],
                        "locator": segment["locator"],
                        "quote": (source_line or quote)[:MAX_QUOTE],
                    }
    return None


def normalise_concepts(
    raw: dict,
    segments: list[dict],
    known: dict[str, str],
    max_concepts: int,
) -> list[dict]:
    """Keep only concepts that exist in the text and carry a literal quote."""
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
        semantic_key = _clean(item.get("semanticKey"), 255)
        concepts.append(
            {
                "name": name,
                "aliases": aliases,
                "semanticKey": semantic_key,
                "summary": _clean(item.get("summary"), 400) or evidence["quote"][:200],
                "topic": _clean(item.get("topic"), 100),
                "importance": _score(item.get("importance")),
                "evidence": [evidence],
                "matchedId": known.get(_norm(semantic_key) if semantic_key else key),
            }
        )
    return concepts


def normalise_relations(
    raw: dict,
    segments: list[dict],
    allowed: set[str],
) -> list[dict]:
    """Keep relations whose claim is quoted from this chunk.

    ``allowed`` is the document-wide concept set, not the chunk's own, so a
    relation stated in chunk 3 may connect a concept defined in chunk 1.
    """
    relations: list[dict] = []
    pair_seen: set[tuple[str, str, str]] = set()
    source_headings = comparison_headings(segments)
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
        if kind == "CONTRASTS_WITH":
            quote = evidence["quote"]
            if not explicit_comparison(quote, start, end) and not any(
                quote in title and comparison_groups(title, {"left": start, "right": end})
                for title in source_headings
            ):
                continue
        pair_seen.add(signature)
        relations.append(
            {
                "from": start,
                "to": end,
                "type": kind,
                "explanation": _clean(item.get("explanation"), 400)
                or evidence["quote"][:200],
                "evidence": [evidence],
            }
        )
    return relations


def normalise(
    raw: dict,
    segments: list[dict],
    known: dict[str, str],
    max_concepts: int,
) -> tuple[list[dict], list[dict]]:
    """Single-chunk validation; kept for direct use and tests."""
    concepts = normalise_concepts(raw, segments, known, max_concepts)
    allowed = {_norm(concept["name"]) for concept in concepts} | set(known)
    return concepts, normalise_relations(raw, segments, allowed)


def extract_all(
    client: ChatModel,
    name: str,
    scope: str,
    segments: list[dict],
    match=None,
    *,
    max_segments: int,
    max_concepts: int,
    max_prompt_chars: int,
    max_chunks: int,
    on_chunk=None,
) -> ExtractedKnowledge:
    """Run one request per chunk, then fold the results together.

    Graph matching happens once over every name in every chunk, so a relation may
    connect a concept found in chunk 3 to an existing node.
    """
    chapters, contexts = chapter_contexts(segments, name)
    segments = [
        {**s, "chapter": contexts.get(s["index"], [{}])[-1].get("topic", "")}
        for s in segments
    ]
    chunks, _planned = plan_chunks(segments, max_segments, max_prompt_chars, max_chunks)
    sample_text = "\n".join(s["text"] for s in segments[:12])
    system_prompt = (
        MATH_SYSTEM_PROMPT
        if is_math_domain(name=name, scope=scope, text=sample_text)
        else SYSTEM_PROMPT
    )
    taxonomy = (
        "\n文档主主题目录（所有分块共用）：" + "、".join(chapters) if chapters else ""
    )
    raws: list[dict] = []
    error: str | None = None
    processed = 0
    for number, chunk in enumerate(chunks, 1):
        try:
            raw = client.complete_json(
                system_prompt.replace("{limit}", str(max_concepts)),
                build_user_prompt(name, scope, chunk, max_concepts) + taxonomy,
            )
        except (ModelUnavailable, ModelOutputError) as exc:
            if not raws:
                raise
            # Keep the chunks that already succeeded instead of discarding them.
            hint = (
                "（JSON 不完整或格式异常：可调小 LLM_MAX_CONCEPTS 后重试）"
                if isinstance(exc, ModelOutputError)
                else ""
            )
            error = f"第 {number}/{len(chunks)} 块失败：{exc}{hint}"
            break
        raws.append(raw)
        processed += len(chunk)
        if on_chunk:
            on_chunk(number, len(chunks), processed)
    names: set[str] = set()
    for raw in raws:
        for item in raw.get("concepts") or []:
            if isinstance(item, dict):
                names.add(_norm(item.get("name")))
                names.add(_norm(item.get("semanticKey")))
        for item in raw.get("relations") or []:
            if isinstance(item, dict):
                names.add(_norm(item.get("from")))
                names.add(_norm(item.get("to")))
    known = match(sorted(name for name in names if name)) if match else {}
    per_chunk = [
        normalise_concepts(raw, chunk, known, max_concepts)
        for chunk, raw in zip(chunks, raws)
    ]
    # Relations are validated against every concept in the document, so a claim
    # stated in one chunk may join a concept defined in another chunk.
    document_concepts = {_norm(item["name"]) for group in per_chunk for item in group}
    allowed = document_concepts | set(known)
    relations: list[dict] = []
    for chunk, raw in zip(chunks, raws):
        relations.extend(normalise_relations(raw, chunk, allowed))
    merged_concepts, merged_relations = merge(
        [item for group in per_chunk for item in group], relations
    )
    classify_concepts(merged_concepts, segments, name)
    return ExtractedKnowledge(
        concepts=merged_concepts,
        relations=merged_relations,
        chunks=len(raws),
        covered_segments=processed,
        total_segments=len(segments),
        error=error,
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
        payload = {key: value for key, value in concept.items() if key != "evidence"}
        db.add(
            KnowledgeCandidate(
                document_id=document.id,
                kind="CONCEPT",
                name=concept["name"],
                payload=payload,
                evidence=concept["evidence"],
                importance=concept.get("importance", 0.0),
                matched_id=concept.get("matchedId"),
            )
        )
    for relation in result.relations:
        payload = {key: value for key, value in relation.items() if key != "evidence"}
        db.add(
            KnowledgeCandidate(
                document_id=document.id,
                kind="RELATION",
                name=f"{relation['from']} → {relation['to']}",
                payload=payload,
                evidence=relation["evidence"],
            )
        )
    document.extraction_status = "READY"
    document.extraction_error = None
    document.extracted_at = utcnow()
    document.processed_segments = result.covered_segments
    document.extraction_progress = 100
    return len(result.concepts), len(result.relations)
