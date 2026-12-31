"""Context recall for learning generation (P2).

Only the current document plus the public graph supply evidence. Nothing here
calls a model, and nothing writes to the graph.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.comparison_evidence import comparison_headings, mentions, names_for_comparison
from app.learning_policy import Policy, Recommendation, recommend

MAX_SECTION_CHARS = 2400
MAX_SECTIONS = 3
MAX_QUOTES = 6
MAX_QUOTE_CHARS = 240
MAX_NEIGHBORS = 12


@dataclass(frozen=True)
class Quote:
    id: str
    segment_index: int
    locator: str
    text: str


@dataclass(frozen=True)
class Section:
    title: str
    locator: str
    text: str


@dataclass
class LearningContext:
    knowledge_id: str
    center_name: str
    center_semantic_key: str
    topic: str
    summary: str
    technology_version: str
    document_id: str | None
    document_name: str
    document_scope: str = ""
    sections: list[Section] = field(default_factory=list)
    quotes: list[Quote] = field(default_factory=list)
    neighbors: list[dict] = field(default_factory=list)
    recommendations: list[Recommendation] = field(default_factory=list)
    subject_title: str = ""
    teaching_parent: str = ""
    teaching_children: dict[str, list[str]] = field(default_factory=dict)
    related_concepts: dict[str, list[dict]] = field(default_factory=dict)
    planning_report: dict = field(default_factory=dict)

    @property
    def document_text(self) -> str:
        return "\n".join(section.text for section in self.sections)

    def quote_by_id(self) -> dict[str, Quote]:
        return {quote.id: quote for quote in self.quotes}


def _is_heading(text: str) -> bool:
    return text.lstrip().startswith("#")


def _segments(document) -> list[dict]:
    segments = document.segments or [] if document is not None else []
    return [segment for segment in segments if isinstance(segment, dict)]


def _section_bounds(segments: list[dict], hit: int, span: int) -> tuple[int, int]:
    start = hit
    while start > 0 and not _is_heading(str(segments[start].get("text", ""))):
        start -= 1
    end = min(len(segments) - 1, hit + span)
    for index in range(hit + 1, min(len(segments), hit + span + 1)):
        if _is_heading(str(segments[index].get("text", ""))):
            end = index - 1
            break
    return start, max(start, end)


def recall_sections(
    segments: list[dict], names: list[str], budget_chars: int = 9000
) -> list[Section]:
    """Return whole sections around mentions of the center concept or peers."""

    if not segments or not names:
        return []
    lowered = [(name or "").lower() for name in names if name]
    hits = [
        index
        for index, segment in enumerate(segments)
        if any(name in str(segment.get("text", "")).lower() for name in lowered)
    ][:40]

    spans: list[tuple[int, int]] = []
    for hit in hits:
        start, end = _section_bounds(segments, hit, span=18)
        if spans and start <= spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end))
        else:
            spans.append((start, end))
        if len(spans) >= MAX_SECTIONS:
            break

    sections: list[Section] = []
    used = 0
    for start, end in spans:
        chunk = [segments[index] for index in range(start, end + 1)]
        text = "\n".join(
            str(segment.get("text", "")).strip() for segment in chunk
        ).strip()
        if not text:
            continue
        if used + len(text) > budget_chars:
            text = text[: max(0, budget_chars - used)]
        if not text:
            break
        title = str(chunk[0].get("text", "")).strip().lstrip("#").strip() or "正文"
        sections.append(
            Section(
                title=title[:80], locator=str(chunk[0].get("locator", "")), text=text
            )
        )
        used += len(text)
        if used >= budget_chars:
            break
    return sections


def recall_quotes(segments: list[dict], names: list[str]) -> list[Quote]:
    """Pick verbatim segment prefixes that the generator may cite."""

    lowered = [(name or "").lower() for name in names if name]
    quotes: list[Quote] = []
    seen: set[int] = set()
    for segment in segments:
        text = str(segment.get("text", "")).strip()
        if len(text) < 12:
            continue
        if not any(name in text.lower() for name in lowered):
            continue
        index = int(segment.get("index", 0))
        if index in seen:
            continue
        seen.add(index)
        quotes.append(
            Quote(
                id=f"ev-doc-{len(quotes) + 1}",
                segment_index=index,
                locator=str(segment.get("locator", "")),
                text=text[:MAX_QUOTE_CHARS],
            )
        )
        if len(quotes) >= MAX_QUOTES:
            break
    return quotes


def graph_neighbors(graph, knowledge_id: str, limit: int = MAX_NEIGHBORS) -> list[dict]:
    def operation(tx, kid, cap):
        result = tx.run(
            """
            MATCH (n:Knowledge {id:$id})-[r]-(other:Knowledge)
            RETURN type(r) AS type, other.id AS id, other.name AS name,
                   other.semanticKey AS semanticKey
            LIMIT $cap
            """,
            id=kid,
            cap=cap,
        )
        return [dict(record) for record in result]

    try:
        return graph.read(operation, knowledge_id, limit)
    except Exception:  # noqa: BLE001 - recall degrades instead of blocking generation
        return []


def document_concepts(graph, knowledge_ids: list[str]) -> list[dict]:
    if not knowledge_ids:
        return []

    def operation(tx):
        return [
            dict(row)
            for row in tx.run(
                """
            MATCH (n:Knowledge) WHERE n.id IN $ids AND n.status = 'PUBLISHED'
            RETURN n.id AS id, n.name AS name, n.semanticKey AS semanticKey
            """,
                ids=knowledge_ids,
            )
        ]

    return graph.read(operation)


def build_context(
    *,
    knowledge: dict,
    document,
    graph,
    policy: Policy,
    technology_version: str,
) -> LearningContext:
    center_key = str(knowledge.get("semanticKey", ""))
    # Keep the graph node's canonical name for objective validation; the
    # curriculum title is supplied separately as topic/context.
    center_name = str(knowledge.get("name", ""))
    center_alias = str(knowledge.get("subjectTitle") or "")
    member_names = [
        str(name).strip()
        for name in knowledge.get("subjectMemberNames", [])
        if str(name).strip()
    ]
    segments = _segments(document)
    neighbors = graph_neighbors(graph, str(knowledge.get("id", "")))

    topic = str(knowledge.get("subjectTopic") or knowledge.get("topic", ""))
    headings = [
        title
        for title in comparison_headings(segments)
        if any(mentions(title, name) for name in names_for_comparison(center_name))
    ]
    concepts = []
    if headings and not policy.concept(center_key, center_name):
        concepts = document_concepts(
            graph, getattr(document, "knowledge_ids", None) or []
        )

    recommendations = recommend(
        policy,
        center_key=center_key,
        center_name=center_name,
        headings=headings,
        document_concepts=concepts,
    )
    names = list(
        dict.fromkeys(
            name
            for name in [
                center_name,
                center_alias,
                *member_names,
                *(item.name for item in recommendations),
            ]
            if name
        )
    )
    sections = recall_sections(segments, names)
    quotes = recall_quotes(segments, names)

    return LearningContext(
        knowledge_id=str(knowledge.get("id", "")),
        center_name=center_name,
        center_semantic_key=center_key,
        topic=topic,
        summary=str(knowledge.get("summary", "")),
        technology_version=technology_version,
        document_id=getattr(document, "id", None),
        document_name=getattr(document, "name", ""),
        document_scope=getattr(document, "scope", "") or "",
        sections=sections,
        quotes=quotes,
        neighbors=neighbors,
        recommendations=recommendations,
        subject_title=center_alias,
    )
