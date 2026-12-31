"""Domain detection and LaTeX string helpers for academic math documents.

The platform defaults to computer-science interview knowledge extraction. When a
document belongs to higher mathematics (or another university math subject),
these helpers switch extraction, expansion and learning generation to math-aware
prompts without affecting existing CS documents.
"""

from __future__ import annotations

import re

_MATH_PREFIXES = (
    "math:",
    "calculus:",
    "algebra:",
    "analysis:",
    "probability:",
    "geometry:",
)

_MATH_TITLE_RE = re.compile(
    r"(?:高等数学|高数|微积分|线性代数|概率论|数理统计|数学分析|离散数学|"
    r"常微分方程|微分方程|复变函数|实变函数|泛函分析|拓扑学|大学数学|基础数学|"
    r"\bcalculus\b|\badvanced[\s_-]*math(?:ematics)?\b|\bmathematics\b)",
    re.IGNORECASE,
)
_MATH_EXACT_SCOPES = frozenset({"数学", "math", "mathematics", "高数", "高等数学"})

_MATH_TERM_RE = re.compile(
    r"(?:极限|导数|可导|微分|全微分|偏导数|偏导|积分|不定积分|定积分|反常积分|"
    r"重积分|曲线积分|曲面积分|中值定理|泰勒公式|洛必达法则|无穷小|无穷级数|"
    r"级数|幂级数|傅里叶级数|收敛|发散|梯度|方向导数|格林公式|高斯公式|"
    r"斯托克斯公式|微分方程|连续|单调|极值|凹凸|拐点|函数)"
)

_LATEX_CMD_RE = re.compile(
    r"\\(?:lim|frac|dfrac|int|iint|iiint|oint|sum|prod|partial|infty|to|Rightarrow|"
    r"Leftrightarrow|Delta|nabla|alpha|beta|gamma|epsilon|delta|theta|lambda|sigma|"
    r"sin|cos|tan|ln|log|sqrt|begin\{align)"
)

_CS_STRONG_RE = re.compile(
    r"\b(?:java|spring|mysql|redis|kafka|rocketmq|docker|kubernetes|linux|tcp|http|"
    r"jvm|hashmap|concurrent|microservice|agent|llm|rag|prompt|nginx|netty)\b",
    re.IGNORECASE,
)

# Control characters produced when a model forgets to double-escape LaTeX
# commands like \begin, \frac, \right, \to inside JSON strings.
_CTRL_LATEX_RE = re.compile(
    r"\x08(?=[a-zA-Z])|\x0c(?=[a-zA-Z])|\x0d(?=[a-zA-Z])"
)
_TAB_LATEX_CMD_RE = re.compile(
    r"\t(?=(?:o\b|an\b|anh\b|imes\b|heta\b|ext\b|extbf\b|extrm\b|ilde\b|au\b|riangle\b|op\b))"
)
_MATH_SPAN_RE = re.compile(r"(\$\$[\s\S]+?\$\$|\$(?!\s)[^$\n]+?(?<!\s)\$)")


def is_math_domain(
    *,
    name: str = "",
    scope: str = "",
    semantic_key: str = "",
    text: str = "",
    concepts: list[dict] | None = None,
) -> bool:
    """Return True when the document or concept clearly belongs to mathematics."""
    key = (semantic_key or "").strip().lower()
    if key.startswith(_MATH_PREFIXES):
        return True
    header = f"{scope or ''} {name or ''}"
    if (scope or "").strip().lower() in _MATH_EXACT_SCOPES or _MATH_TITLE_RE.search(header):
        return True
    if concepts:
        keys = [str(item.get("semanticKey") or "").strip().lower() for item in concepts]
        math_keys = sum(1 for item in keys if item.startswith(_MATH_PREFIXES))
        if math_keys and math_keys * 2 >= max(len(keys), 1):
            return True
    if text:
        sample = text[:8000]
        if _CS_STRONG_RE.search(header):
            return False
        latex_hits = len(_LATEX_CMD_RE.findall(sample))
        term_hits = len(_MATH_TERM_RE.findall(sample))
        if latex_hits >= 4 and term_hits >= 3:
            return True
        if term_hits >= 8 and not _CS_STRONG_RE.search(sample):
            return True
    return False


def repair_latex_control_chars(text: str) -> str:
    """Restore LaTeX commands mangled by single-backslash JSON escapes."""
    if not text:
        return text

    def _fix_ctrl(match: re.Match[str]) -> str:
        ch = match.group(0)
        if ch == "\x08":
            return r"\b"
        if ch == "\x0c":
            return r"\f"
        if ch == "\x0d":
            return r"\r"
        return ch

    fixed = _CTRL_LATEX_RE.sub(_fix_ctrl, text)
    if "\t" in fixed:
        fixed = _MATH_SPAN_RE.sub(
            lambda m: _TAB_LATEX_CMD_RE.sub(r"\\t", m.group(0)),
            fixed,
        )
    return fixed
