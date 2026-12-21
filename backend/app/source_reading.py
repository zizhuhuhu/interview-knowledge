"""Resolve readable source sections without asking the model to rewrite them."""

import re
from bisect import bisect_right
from dataclasses import dataclass


@dataclass(frozen=True)
class Heading:
    start: int
    end: int
    depth: int
    title: str


def markdown_headings(text: str) -> list[Heading]:
    events = []
    fence = ""
    offset = 0
    for line in text.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            token = marker[1]
            if not fence:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = ""
        elif not fence:
            match = re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if match:
                title = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", match[2]).strip(" *`")
                events.append((offset, len(match[1]), title))
        offset += len(line)
    return [
        Heading(
            start,
            next((p for p, d, _ in events[i + 1 :] if d <= depth), len(text)),
            depth,
            title,
        )
        for i, (start, depth, title) in enumerate(events)
    ]


def _mentions(title: str, name: str) -> bool:
    # Hash must not match HashMap; Chinese terms do not have word boundaries.
    pattern = re.escape(name.strip())
    if name.isascii():
        pattern = r"(?<![\w])" + pattern + r"(?![\w])"
    return bool(name.strip() and re.search(pattern, title, re.IGNORECASE))


def split_afterword(body: str) -> tuple[str, str]:
    """Fold only explicit standalone afterword markers; never remove source text."""
    fence = ""
    offset = 0
    for line in body.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            token = marker[1]
            if not fence:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = ""
        elif not fence and line.strip() in {
            "说一点心里话。",
            "说一点心里话",
            "写在最后",
            "写在最后。",
        }:
            return body[:offset].rstrip(), body[offset:].strip()
        offset += len(line)
    return body, ""


def _text_spans(text: str, fragment: str) -> list[tuple[int, int]]:
    """Quotes may differ only in whitespace after paragraph extraction."""
    if not fragment.strip():
        return []
    exact = [
        (match.start(), match.end()) for match in re.finditer(re.escape(fragment), text)
    ]
    if exact:
        return exact
    pattern = r"\s+".join(re.escape(part) for part in fragment.split())
    return [(match.start(), match.end()) for match in re.finditer(pattern, text)]


def evidence_heading(
    markdown: str, headings: list[Heading], segment: dict, evidence: dict
) -> Heading | None:
    """Resolve actual source text; extracted line locators are never offsets.

    Prefer the complete evidence segment to disambiguate repeated short quotes.
    If matching text occurs under different headings, decline to guess.
    """
    quote = evidence.get("quote", "")
    if quote.strip() and not _text_spans(segment["text"], quote):
        return None
    # The saved segment provides a more precise anchor than a short quote.
    for fragment in (segment["text"], quote):
        spans = _text_spans(markdown, fragment)
        if not spans:
            continue
        resolved = set()
        for start, end in spans:
            quote_spans = _text_spans(markdown[start:end], quote)
            if quote.strip() and not quote_spans:
                continue
            position = start + (quote_spans[0][0] if quote_spans else 0)
            enclosing = [h for h in headings if h.start <= position < h.end]
            if not enclosing:
                # A repeated quote in the preface must not silently disappear.
                resolved.add(None)
            else:
                resolved.add(max(enclosing, key=lambda h: h.depth))
        if len(resolved) == 1:
            return next(iter(resolved))
    return None


def source_sections(
    name: str, segments: list[dict], evidence: list[dict], markdown: str | None = None
) -> list[dict]:
    """Prefer complete dedicated headings, including nested explanations/code.

    Without a dedicated heading, show the evidence's enclosing section. For
    non-Markdown sources, explicitly return extracted context rather than claim
    that a few PDF paragraphs are the complete article.
    """
    by_index = {s["index"]: i for i, s in enumerate(segments)}
    anchors = [
        by_index[e["segmentIndex"]]
        for e in evidence
        if e.get("segmentIndex") in by_index
    ]
    if markdown is None:
        ranges = sorted({(max(0, i - 1), min(len(segments), i + 3)) for i in anchors})
        merged: list[tuple[int, int]] = []
        for start, end in ranges:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        return [
            {
                "heading": "原文上下文",
                "locator": segments[start]["locator"],
                "body": "\n\n".join(s["text"] for s in segments[start:end]),
                "format": "text",
                "match": "context",
                "key": f"context:{start}",
            }
            for start, end in merged
        ]

    headings = markdown_headings(markdown)
    dedicated = [h for h in headings if _mentions(h.title, name)]
    chosen = dedicated
    if not chosen:
        chosen = []
        unresolved = []
        for item in evidence:
            index = by_index.get(item.get("segmentIndex"))
            if index is None:
                continue
            heading = evidence_heading(markdown, headings, segments[index], item)
            if heading:
                chosen.append(heading)
            else:
                unresolved.append(item)
        fallback = source_sections(name, segments, unresolved) if unresolved else []
        if not chosen:
            return fallback
    else:
        fallback = []

    # A parent section already includes all its child explanations.
    chosen = sorted(set(chosen), key=lambda h: (h.start, -h.end))
    sections = []
    for heading in chosen:
        if sections and heading.start < sections[-1].end:
            continue
        sections.append(heading)
    line_starts = [m.start() for m in re.finditer(r"(?m)^", markdown)]
    result = []
    for heading in sections:
        body, afterword = split_afterword(markdown[heading.start : heading.end].strip())
        result.append(
            {
                "heading": heading.title,
                "locator": f"第 {bisect_right(line_starts, heading.start)}–{bisect_right(line_starts, max(heading.start, heading.end - 1))} 行",
                "body": body,
                "afterword": afterword,
                "format": "markdown",
                "match": "section",
                "key": f"section:{heading.start}",
            }
        )
    return result + fallback
