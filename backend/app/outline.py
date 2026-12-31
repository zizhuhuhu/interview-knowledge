"""Use source chapters as the taxonomy, never per-chunk model labels."""

import re
from collections import Counter
from pathlib import Path

INTRO = {"前言", "目录", "引言", "序言", "toc", "contents"}
_MARKDOWN_SUFFIXES = {".md", ".markdown"}
# Non-Markdown extractors emit page/slide/sheet/paragraph/web locators without
# Markdown code fences; `# ...` lines in those texts are code comments, not H1s.
_NON_MARKDOWN_LOCATOR = re.compile(
    r"^(第\s*\d+\s*页|第\s*\d+\s*页幻灯片|工作表\s+|表格\s*\d+|JSON\s*内容|网页正文|第\s*\d+\s*个段落)"
)
_COMMENT_LIKE_HEADING = re.compile(
    r'["\'`]|--[a-zA-Z]|:\d{2,5}\b|\.(?:ya?ml|json|conf|sh|py|java|xml|ini)\b|[/\\](?:etc|usr|var|sys|bin|app)\b|^\s*(?:第一|第二|第三|第四)阶段[:：]'
)


def _is_markdown_source(segments: list[dict], document_name: str = "") -> bool:
    suffix = Path(document_name).suffix.lower() if document_name else ""
    if suffix:
        return suffix in _MARKDOWN_SUFFIXES
    if not segments:
        return False
    locators = [str(s.get("locator") or "").strip() for s in segments if s.get("locator")]
    if locators and all(_NON_MARKDOWN_LOCATOR.match(loc) for loc in locators):
        return False
    return True


def _is_valid_chapter_title(title: str) -> bool:
    if not title or title.lower() in INTRO:
        return False
    if re.match(r"^\d+[.、．]|.*[?？]$", title):
        return False
    if _COMMENT_LIKE_HEADING.search(title):
        return False
    if len(title) > 30 and re.search(r"[，。；,;!！]", title):
        return False
    return True


def chapter_contexts(
    segments: list[dict], document_name: str = ""
) -> tuple[list[str], dict[int, list[dict]]]:
    """Read ATX headings outside fenced code; retain offsets for mixed blocks.

    H2 is preferred when a document has an H1 title. One-level documents use
    their own heading level. Question headings never become main chapters.
    Non-Markdown sources (PDF/DOCX/PPTX/etc.) skip ATX `#` scanning so shell or
    Dockerfile comments are never mistaken for chapter headings.
    """
    if not _is_markdown_source(segments, document_name):
        return [], {}
    events: list[tuple[int, int, int, str]] = []
    fence = ""
    for segment in segments:
        offset = 0
        for line in segment["text"].splitlines(keepends=True):
            stripped = line.strip()
            marker = re.match(r"^(`{3,}|~{3,})", stripped)
            if marker:
                token = marker[1]
                if not fence:
                    fence = token
                elif token[0] == fence[0] and len(token) >= len(fence):
                    fence = ""
            elif not fence:
                heading = re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
                if heading:
                    title = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", heading[2]).strip(
                        " *`"
                    )
                    events.append((segment["index"], offset, len(heading[1]), title))
            offset += len(line)
    eligible = [e for e in events if _is_valid_chapter_title(e[3])]
    counts = Counter(e[2] for e in eligible)
    # A solitary H1 is a title, not a one-topic taxonomy.
    level = (
        2
        if counts[2] and counts[1] <= 1
        else next((n for n in sorted(counts) if counts[n] >= 2), None)
    )
    if level is None:
        return [], {}
    chapters = list(dict.fromkeys(e[3] for e in eligible if e[2] == level))
    allowed = set(chapters)
    events_by_segment: dict[int, list[tuple]] = {}
    for event in events:
        events_by_segment.setdefault(event[0], []).append(event)
    contexts: dict[int, list[dict]] = {}
    chapter = ""
    stack: list[tuple[int, str]] = []
    for segment in segments:
        spans = [{"offset": 0, "topic": chapter, "path": [t for _, t in stack]}]
        for _, offset, depth, title in events_by_segment.get(segment["index"], []):
            if depth <= level:
                chapter = title if depth == level and title in allowed else ""
                stack = [(depth, title)] if chapter else []
            elif chapter:
                stack = [(d, t) for d, t in stack if d < depth] + [(depth, title)]
            spans.append(
                {"offset": offset, "topic": chapter, "path": [t for _, t in stack]}
            )
        contexts[segment["index"]] = spans
    return chapters, contexts


def classify_concepts(
    concepts: list[dict], segments: list[dict], document_name: str = ""
) -> list[dict]:
    chapters, contexts = chapter_contexts(segments, document_name)
    if not chapters:
        return concepts
    by_index = {s["index"]: s for s in segments}
    for concept in concepts:
        choices: list[dict] = []
        for evidence in concept.get("evidence", []):
            index = evidence.get("segmentIndex")
            segment = by_index.get(index)
            if not segment:
                continue
            quote = evidence.get("quote", "")
            position = segment["text"].find(quote)
            if position < 0 and quote.strip():
                found = re.search(
                    r"\s+".join(re.escape(p) for p in quote.split()),
                    segment["text"],
                    re.IGNORECASE,
                )
                if found:
                    position = found.start()
            # Whitespace-normalized evidence remains valid; use block context.
            position = max(position, 0)
            context = next(
                (s for s in reversed(contexts[index]) if s["offset"] <= position),
                contexts[index][0],
            )
            if context["topic"]:
                choices.append(context)
        if choices:
            counts = Counter(c["topic"] for c in choices)

            # Prefer a dedicated subsection over repeated incidental mentions.
            def compact(value):
                return re.sub(r"\s+", "", value).lower()

            name = compact(concept.get("name", ""))
            scores = {topic: count for topic, count in counts.items()}
            for choice in choices:
                if name and any(name in compact(title) for title in choice["path"][1:]):
                    scores[choice["topic"]] += 3
            proposed = concept.get("topic", "")
            if proposed in scores:
                scores[proposed] += 2
            topic = max(scores, key=scores.get)
            chosen = next(c for c in choices if c["topic"] == topic)
            concept["topic"] = topic
            concept["sectionPath"] = " / ".join(chosen["path"])
            concept["topicOrder"] = chapters.index(topic)
        else:
            concept["topic"] = "待归类"
            concept["sectionPath"] = ""
            concept["topicOrder"] = len(chapters)
    return concepts
