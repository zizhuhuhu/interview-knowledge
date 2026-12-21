"""Recognize source passages that explicitly compare named concepts."""

import re
import unicodedata

_COMPARISON = re.compile(
    r"区别|对比|比较|辨析|差异|异同|不同|相比|选型|如何选择|怎么选|\b(vs|versus|compare|comparison|differences?)\b",
    re.IGNORECASE,
)
_IDENTIFIER = r"A-Za-z0-9_$"
_MARKDOWN_HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+)$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_JOIN = re.compile(
    r"(?:和|与|及|以及|或|还是|、|，|,|/|vs\.?|versus|and|or|with|对比|相比|比|和/或)",
    re.IGNORECASE,
)
_PAIRED_QUESTION = re.compile(
    r"^(?:\d+\s*[.、]\s*)?[🌟⭐★ ]*(?:请)?(?:聊聊|谈谈|说说|介绍一下)\s*"
    r"(.+?)\s*(?:和|与|以及|、)\s*(.+?)[？?](?:\s*[（(](?:补充|扩展)[）)])?$"
)


def mention_spans(text: str, name: str) -> list[tuple[int, int]]:
    term = unicodedata.normalize("NFKC", name).strip()
    if not term:
        return []
    return [
        match.span()
        for match in re.finditer(
            rf"(?<![{_IDENTIFIER}]){re.escape(term)}(?![{_IDENTIFIER}])",
            unicodedata.normalize("NFKC", text),
            re.IGNORECASE,
        )
    ]


def mentions(text: str, name: str) -> bool:
    return bool(mention_spans(text, name))


def names_for_comparison(name: str) -> tuple[str, ...]:
    method = re.fullmatch(r"([A-Za-z_$][\w$.]*)\([^()]*\)", name)
    return (name, method[1].rsplit(".", 1)[-1]) if method else (name,)


def comparison_signal(text: str) -> bool:
    return bool(_COMPARISON.search(text))


def explicit_comparison(text: str, left: str, right: str) -> bool:
    if not comparison_signal(text):
        return False
    left_spans = [
        span
        for name in names_for_comparison(left)
        for span in mention_spans(text, name)
    ]
    right_spans = [
        span
        for name in names_for_comparison(right)
        for span in mention_spans(text, name)
    ]
    return any(b <= c or d <= a for a, b in left_spans for c, d in right_spans)


def comparison_groups(title: str, names: dict[str, str]) -> list[set[str]]:
    title = unicodedata.normalize("NFKC", title)
    spans = [
        (start, end, key)
        for key, name in names.items()
        for alias in names_for_comparison(name)
        for start, end in mention_spans(title, alias)
    ]
    longest = sorted(
        (start, end, key)
        for start, end, key in set(spans)
        if not any(
            a <= start and end <= b and (a < start or end < b) for a, b, _ in spans
        )
    )
    groups: list[set[str]] = []
    end = 0
    group: set[str] = set()
    for start, right, key in longest:
        separator = title[end:start].strip(" `*_（）()")
        if start >= end and not _JOIN.fullmatch(separator):
            if len(group) > 1:
                groups.append(group)
            group = set()
        if start >= end:
            group.add(key)
            end = right
    if len(group) > 1:
        groups.append(group)
    return groups


def comparison_headings(segments: list[dict]) -> list[str]:
    result = []
    fence = ""
    discussion: tuple[str, str, str] | None = None
    body: list[str] = []

    def record_discussion() -> None:
        if discussion is None:
            return
        title, left, right = discussion
        excerpt = "\n".join(body)
        # A shared assumption or an explicit paired explanation can establish
        # a comparison even when the heading introduces the concepts informally.
        assumptions = all(
            re.search(
                rf"^\s*[*`]*{re.escape(name.strip(' *`'))}[*`]*\s*(?:认为|假设)",
                excerpt,
                re.MULTILINE,
            )
            for name in (left, right)
        )
        paired_explanation = "前者" in excerpt and "后者" in excerpt
        if assumptions or paired_explanation:
            result.append(title)

    for segment in segments:
        for line in str(segment.get("text", "")).splitlines():
            marker = _FENCE.match(line)
            if marker:
                if not fence:
                    fence = marker[1]
                elif marker[1].startswith(fence):
                    fence = ""
                continue
            if not fence and (heading := _MARKDOWN_HEADING.match(line)):
                record_discussion()
                discussion = None
                body = []
                title = heading[1].strip()
                if comparison_signal(title):
                    result.append(title)
                elif paired := _PAIRED_QUESTION.fullmatch(title):
                    discussion = (title, *paired.groups())
            elif (
                discussion is not None and not fence and line.strip() and len(body) < 12
            ):
                body.append(line)
    record_discussion()
    return result
