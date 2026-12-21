"""Local PII redaction and section segmentation for member resumes.

All redaction runs strictly locally before any resume text is persisted to
``resume_analyses`` or sent to an LLM. Raw sensitive values are never stored in
the redaction summary.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SECTION_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "PROFILE",
        "基本信息",
        re.compile(
            r"^(?:基本信息|个人信息|个人资料|联系方式|profile|personal\s+info(?:rmation)?)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EDUCATION",
        "教育背景",
        re.compile(
            r"^(?:教育背景|教育经历|学历背景|学术背景|education)$",
            re.IGNORECASE,
        ),
    ),
    (
        "SKILLS",
        "专业技能",
        re.compile(
            r"^(?:专业技能|技术栈|技能清单|核心技能|技术能力|个人技能|掌握技能|skills?|technical\s+skills?)$",
            re.IGNORECASE,
        ),
    ),
    (
        "EXPERIENCE",
        "实习与工作经历",
        re.compile(
            r"^(?:实习经历|工作经历|实习与工作经历|工作经验|实习经验|任职经历|experience|work\s+experience|internships?)$",
            re.IGNORECASE,
        ),
    ),
    (
        "PROJECTS",
        "项目经历",
        re.compile(
            r"^(?:项目经历|项目经验|核心项目|个人项目|代表项目|projects?|project\s+experience)$",
            re.IGNORECASE,
        ),
    ),
    (
        "AWARDS",
        "获奖与荣誉",
        re.compile(
            r"^(?:获奖情况|荣誉奖项|所获荣誉|竞赛经历|资格证书|证书与奖项|awards?|honors?)$",
            re.IGNORECASE,
        ),
    ),
    (
        "SUMMARY",
        "个人总结",
        re.compile(
            r"^(?:自我评价|个人总结|个人优势|求职意向|summary|about\s+me)$",
            re.IGNORECASE,
        ),
    ),
]

SECTION_LABELS = {code: label for code, label, _ in SECTION_PATTERNS}
SECTION_LABELS["GENERAL"] = "正文内容"

CATEGORY_LABELS = {
    "NAME": "姓名",
    "PHONE": "手机号",
    "EMAIL": "邮箱",
    "ID_CARD": "身份证号",
    "SOCIAL": "社交账号",
    "URL": "个人链接",
    "PERSONAL_FIELD": "个人信息字段",
}

_ID_CARD_RE = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9._%+-])"
)
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?86[\s-]?)?1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?!\d)"
)
_SOCIAL_RE = re.compile(
    r"((?:微信(?:号)?|WeChat|WX|QQ(?:号)?)\s*[：:]\s*)([A-Za-z0-9_.\-]{4,28})",
    re.IGNORECASE,
)
_URL_RE = re.compile(
    r"(?:https?://[^\s，。,；;）)]+|(?:github\.com|gitee\.com|linkedin\.com/in|blog\.csdn\.net|juejin\.cn/user)/[^\s，。,；;）)]+)",
    re.IGNORECASE,
)
_LABELED_NAME_RE = re.compile(
    r"(姓名\s*[：:]\s*)([^\s|｜/，,；;]{2,20})"
)
_LABELED_PERSONAL_RE = re.compile(
    r"((?:出生日期|出生年月|生日|年龄|性别|籍贯|现居地|居住地|家庭住址|联系地址|通讯地址|地址|学号|政治面貌|民族)\s*[：:]\s*)([^\n|｜；;]{1,36})"
)

_HEADER_NON_NAMES = {
    "个人简历",
    "求职简历",
    "中文简历",
    "简历",
    "基本信息",
    "个人信息",
    "个人资料",
    "教育背景",
    "教育经历",
    "专业技能",
    "技能清单",
    "项目经历",
    "项目经验",
    "实习经历",
    "工作经历",
    "获奖情况",
    "自我评价",
    "求职意向",
    "后端开发",
    "前端开发",
    "软件工程",
    "计算机",
    "开发工程师",
    "实习生",
    "校招简历",
}
_CJK_NAME_RE = re.compile(r"^[\u4e00-\u9fff]{2,4}$")


@dataclass(frozen=True)
class RedactionResult:
    segments: list[dict]
    summary: dict


def _detect_section(line: str) -> str | None:
    cleaned = re.sub(r"^[\s#*•·\-—\d.、()（）【】\[\]]+", "", line.strip())
    cleaned = cleaned.rstrip("：:").strip()
    if not cleaned or len(cleaned) > 32:
        return None
    for code, _, pattern in SECTION_PATTERNS:
        if pattern.match(cleaned):
            return code
    return None


def _redact_line(line: str, counts: dict[str, int], *, allow_header_name: bool) -> str:
    text = line

    def replace_with(category: str, token: str):
        def _inner(_match: re.Match[str]) -> str:
            counts[category] = counts.get(category, 0) + 1
            return token

        return _inner

    def replace_group2(category: str, token: str):
        def _inner(match: re.Match[str]) -> str:
            counts[category] = counts.get(category, 0) + 1
            return f"{match.group(1)}{token}"

        return _inner

    text = _ID_CARD_RE.sub(replace_with("ID_CARD", "[已脱敏:身份证号]"), text)
    text = _EMAIL_RE.sub(replace_with("EMAIL", "[已脱敏:邮箱]"), text)
    text = _PHONE_RE.sub(replace_with("PHONE", "[已脱敏:手机号]"), text)
    text = _SOCIAL_RE.sub(replace_group2("SOCIAL", "[已脱敏:社交账号]"), text)
    text = _URL_RE.sub(replace_with("URL", "[已脱敏:个人链接]"), text)
    text = _LABELED_NAME_RE.sub(replace_group2("NAME", "[已脱敏:姓名]"), text)
    text = _LABELED_PERSONAL_RE.sub(
        replace_group2("PERSONAL_FIELD", "[已脱敏:个人信息]"), text
    )

    if allow_header_name:
        stripped = text.strip()
        if _CJK_NAME_RE.match(stripped) and stripped not in _HEADER_NON_NAMES:
            counts["NAME"] = counts.get("NAME", 0) + 1
            text = "[已脱敏:姓名]"

    return text


def _flush_segment(
    out_segments: list[dict], buffer: list[str], locator: str, section: str
) -> None:
    joined = "\n".join(line for line in buffer if line.strip()).strip()
    if joined:
        out_segments.append(
            {
                "locator": locator,
                "section": section,
                "sectionLabel": SECTION_LABELS.get(section, "正文内容"),
                "text": joined,
            }
        )
    buffer.clear()


def redact_resume_segments(raw_segments: list[dict]) -> RedactionResult:
    """Redact PII and group resume text into section-aware segments."""
    counts: dict[str, int] = {}
    out_segments: list[dict] = []
    current_section = "GENERAL"
    seen_non_empty_lines = 0

    for seg in raw_segments:
        locator = str(seg.get("locator") or "正文").strip()
        raw_text = str(seg.get("text") or "")
        if not raw_text.strip():
            continue

        lines = raw_text.splitlines()
        buffer: list[str] = []
        buffer_section = current_section

        for raw_line in lines:
            stripped = raw_line.strip()
            if not stripped:
                continue
            detected = _detect_section(stripped)
            if detected is not None:
                _flush_segment(out_segments, buffer, locator, buffer_section)
                current_section = detected
                buffer_section = detected
                continue
            seen_non_empty_lines += 1
            allow_header_name = (
                seen_non_empty_lines <= 3
                and current_section in {"GENERAL", "PROFILE"}
            )
            redacted = _redact_line(
                stripped, counts, allow_header_name=allow_header_name
            )
            buffer.append(redacted)

        _flush_segment(out_segments, buffer, locator, buffer_section)

    total = sum(counts.values())
    summary = {
        "total": total,
        "counts": counts,
        "labels": {k: CATEGORY_LABELS[k] for k in counts if k in CATEGORY_LABELS},
        "redactedBeforeLlm": True,
    }
    return RedactionResult(segments=out_segments, summary=summary)
