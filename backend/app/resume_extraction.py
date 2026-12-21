"""Structured resume tech recognition with verbatim evidence verification.

Takes already-redacted resume segments and extracts:
- structured profile (summary, categorized skills, projects, experiences)
- grounded technology points with verbatim evidence quotes and locators

When an OpenAI-compatible LLM is configured, it runs LLM extraction first and
verifies every quote against the redacted resume text, then supplements any
missed public-graph concepts via local lexical scanning. When no LLM is
configured, it runs purely locally in ``RULE_ONLY`` mode so the feature remains
usable and testable without external API keys.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from uuid import uuid4

from app.config import Settings
from app.llm import ChatModel, ModelOutputError, ModelUnavailable

logger = logging.getLogger(__name__)

# Generic Chinese/English terms that must never be blindly added by lexical scan
# (they frequently appear in unrelated resume prose like "Multi-Agent",
# "Map-Reduce", "Spring Cloud Stream", "阈值", "列表", "集合").
NOISE_LEXICAL_TERMS = {
    "multi",
    "stream",
    "reduce",
    "set",
    "map",
    "list",
    "ask",
    "exec",
    "execute",
    "socket",
    "thread",
    "key",
    "value",
    "lock",
    "cache",
    "index",
    "sql",
    "io",
    "集合",
    "列表",
    "阈值",
    "同步",
    "异步",
    "进程",
    "并发",
    "并行",
    "持久化",
    "基础",
    "对象",
    "锁",
    "缓存",
    "索引",
    "事务",
    "优化",
    "配置",
    "命令",
    "连接",
    "协议",
    "框架",
    "数据",
    "模型",
    "任务",
    "服务",
    "节点",
    "版本",
    "架构",
    "设计",
    "策略",
    "机制",
    "原理",
    "内存",
    "磁盘",
    "文件",
    "网络",
}

COMMON_TECH_TERMS: list[tuple[str, str]] = [
    ("Java", "编程语言"),
    ("Python", "编程语言"),
    ("Go", "编程语言"),
    ("C++", "编程语言"),
    ("TypeScript", "编程语言"),
    ("JavaScript", "编程语言"),
    ("JVM", "Java 核心"),
    ("JMM", "Java 核心"),
    ("垃圾回收", "Java 核心"),
    ("线程池", "并发编程"),
    ("ConcurrentHashMap", "并发编程"),
    ("ThreadLocal", "并发编程"),
    ("ReentrantLock", "并发编程"),
    ("AQS", "并发编程"),
    ("CAS", "并发编程"),
    ("Synchronized", "并发编程"),
    ("Volatile", "并发编程"),
    ("Spring Boot", "后端框架"),
    ("Spring Cloud", "微服务"),
    ("Spring MVC", "后端框架"),
    ("Spring", "后端框架"),
    ("MyBatis", "持久层框架"),
    ("MyBatis-Plus", "持久层框架"),
    ("Netty", "网络编程"),
    ("MySQL", "数据库"),
    ("InnoDB", "数据库"),
    ("MVCC", "数据库"),
    ("B+树", "数据库"),
    ("事务隔离级别", "数据库"),
    ("索引优化", "数据库"),
    ("分库分表", "数据库"),
    ("Redis", "缓存"),
    ("Redisson", "缓存"),
    ("分布式锁", "分布式系统"),
    ("缓存穿透", "缓存"),
    ("缓存雪崩", "缓存"),
    ("缓存击穿", "缓存"),
    ("Kafka", "消息队列"),
    ("RabbitMQ", "消息队列"),
    ("RocketMQ", "消息队列"),
    ("Elasticsearch", "搜索引擎"),
    ("MongoDB", "数据库"),
    ("PostgreSQL", "数据库"),
    ("Docker", "云原生与运维"),
    ("Kubernetes", "云原生与运维"),
    ("Nginx", "中间件"),
    ("Linux", "操作系统"),
    ("Git", "工程工具"),
    ("Maven", "工程工具"),
    ("Dubbo", "微服务"),
    ("Nacos", "微服务"),
    ("Sentinel", "微服务"),
    ("ZooKeeper", "分布式系统"),
    ("gRPC", "网络编程"),
    ("HTTP", "计算机网络"),
    ("TCP", "计算机网络"),
    ("WebSocket", "计算机网络"),
    ("Vue", "前端框架"),
    ("React", "前端框架"),
    ("MinIO", "对象存储"),
    ("Neo4j", "图数据库"),
]

SYSTEM_PROMPT = """你是校招技术简历结构化分析助手。输入文本已经过本地隐私脱敏（包含 [已脱敏:...] 占位符）。
请仅基于给定的脱敏简历内容提取结构化技术信息，严格输出一个 JSON 对象，不要输出任何额外说明或 Markdown 代码块。

要求：
1. 绝对不要猜测、还原或编造任何个人隐私信息（姓名、电话、邮箱、公司真实全称若已脱敏等）。
2. 所有识别出的技术点（techPoints）必须在简历正文中有明确出处，evidenceQuote 必须逐字摘自输入文本，evidenceLocator 必须来自输入段落的 locator。
3. 重点识别可用于技术面试考察的具体技术、框架、中间件、数据库、底层原理、并发/分布式机制等。
4. techPoints 中的 name 必须是**原子化的单个技术概念或组件名**（例如把「ThreadLocal + Redis 二级缓存」拆成两条独立的 techPoints：「ThreadLocal」和「Redis」；把「Redis SETNX + Lua 分布式锁」拆成「SETNX」「Lua 脚本」「分布式锁」；把「缓存雪崩/穿透/击穿」拆成三条），不要把多个技术用「+」「/」或业务功能描述拼接成一条复合短语；复合架构亮点请放在 projects.highlights 中。
5. 必须返回如下 JSON 结构：
{
  "summary": "1-2句技术背景摘要（不含个人信息）",
  "skills": [
    {"category": "分类名，如后端框架/数据库/缓存/并发", "items": ["技能1", "技能2"]}
  ],
  "projects": [
    {
      "name": "项目名称",
      "role": "担任角色（没有则留空字符串）",
      "period": "时间段（没有则留空字符串）",
      "summary": "一句话项目概述",
      "highlights": ["核心技术亮点1", "核心技术亮点2"],
      "techStack": ["Java", "Redis"],
      "locator": "第 1 页"
    }
  ],
  "experiences": [
    {
      "role": "岗位/角色",
      "period": "时间段（没有则留空字符串）",
      "summary": "经历概述",
      "highlights": ["技术亮点"],
      "techStack": ["MySQL"],
      "locator": "第 1 页"
    }
  ],
  "techPoints": [
    {
      "name": "具体技术或知识点名称",
      "category": "所属分类，如数据库/缓存/并发/后端框架",
      "contextType": "PROJECT 或 EXPERIENCE 或 SKILL",
      "projectName": "关联项目名（若来自项目经历，否则留空字符串）",
      "evidenceQuote": "逐字摘自简历原文的短句证据（10-120字）",
      "evidenceLocator": "对应段落 locator",
      "confidence": 0.9
    }
  ]
}"""


@dataclass(frozen=True)
class ResumeExtractionResult:
    structured_profile: dict
    tech_points: list[dict]
    extraction_mode: str
    model_name: str


def _normalize_space(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").lower())


def _term_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term.strip())
    is_ascii = bool(re.fullmatch(r"[A-Za-z0-9_+.#\- ]+", term.strip()))
    if is_ascii:
        return re.compile(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


def _extract_snippet(text: str, start: int, end: int, max_len: int = 100) -> str:
    # Expand to line or sentence boundaries for a clean, readable quote.
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    line = text[line_start:line_end].strip()
    if len(line) <= max_len:
        return line
    rel_start = max(0, start - line_start - 30)
    rel_end = min(len(line), end - line_start + 50)
    snippet = line[rel_start:rel_end].strip()
    if rel_start > 0:
        snippet = "…" + snippet
    if rel_end < len(line):
        snippet = snippet + "…"
    return snippet


def _verify_quote(
    quote: str, name: str, locator_hint: str, segments: list[dict]
) -> tuple[bool, str, str]:
    """Verify whether a quote or term is genuinely present in redacted segments."""
    norm_quote = _normalize_space(quote)
    if len(norm_quote) >= 4:
        for seg in segments:
            if norm_quote in _normalize_space(seg.get("text", "")):
                return True, quote.strip()[:200], str(seg.get("locator") or locator_hint or "正文")

    # Fallback: locate the term itself in redacted segments and return verbatim snippet.
    if name.strip():
        pattern = _term_pattern(name)
        for seg in segments:
            text = str(seg.get("text") or "")
            match = pattern.search(text)
            if match:
                return (
                    True,
                    _extract_snippet(text, match.start(), match.end()),
                    str(seg.get("locator") or locator_hint or "正文"),
                )
    return False, quote.strip()[:200], str(locator_hint or "正文")


def _context_type_for_section(section: str) -> str:
    if section == "PROJECTS":
        return "PROJECT"
    if section == "EXPERIENCE":
        return "EXPERIENCE"
    return "SKILL"


def _lexical_scan(
    segments: list[dict], catalog_nodes: list[dict] | None = None
) -> tuple[list[dict], dict[str, list[str]]]:
    """Scan redacted segments for catalog concepts and common backend technologies."""
    candidates: list[tuple[str, str]] = []
    seen_terms: set[str] = set()

    for node in catalog_nodes or []:
        name = str(node.get("name") or "").strip()
        topic = str(node.get("topic") or node.get("scope") or "技术知识").strip()
        if (
            len(name) >= 2
            and name.lower() not in seen_terms
            and name.lower() not in NOISE_LEXICAL_TERMS
        ):
            seen_terms.add(name.lower())
            candidates.append((name, topic))
        raw_aliases = node.get("aliases") or ""
        aliases = (
            raw_aliases
            if isinstance(raw_aliases, list)
            else str(raw_aliases).split(",")
        )
        for alias in aliases:
            clean = str(alias).strip()
            if (
                len(clean) >= 2
                and clean.lower() not in seen_terms
                and clean.lower() not in NOISE_LEXICAL_TERMS
            ):
                seen_terms.add(clean.lower())
                candidates.append((clean, topic))

    for term, category in COMMON_TECH_TERMS:
        if term.lower() not in seen_terms and term.lower() not in NOISE_LEXICAL_TERMS:
            seen_terms.add(term.lower())
            candidates.append((term, category))

    # Prefer longer terms first so "Spring Boot" matches before "Spring".
    candidates.sort(key=lambda pair: len(pair[0]), reverse=True)

    found: list[dict] = []
    by_category: dict[str, list[str]] = {}
    recorded: set[str] = set()

    for term, category in candidates:
        if term.lower() in recorded:
            continue
        pattern = _term_pattern(term)
        best_seg = None
        best_match = None
        for seg in segments:
            match = pattern.search(str(seg.get("text") or ""))
            # Prefer PROJECT / EXPERIENCE mentions over generic SKILL lists.
            if match and (
                best_seg is None or seg.get("section") in {"PROJECTS", "EXPERIENCE"}
            ):
                best_seg = seg
                best_match = match
                if seg.get("section") == "PROJECTS":
                    break
        if best_seg is not None and best_match is not None:
            recorded.add(term.lower())
            text = str(best_seg.get("text") or "")
            found.append(
                {
                    "id": str(uuid4()),
                    "name": term,
                    "category": category or "技术知识",
                    "contextType": _context_type_for_section(
                        str(best_seg.get("section") or "GENERAL")
                    ),
                    "projectName": "",
                    "evidenceQuote": _extract_snippet(
                        text, best_match.start(), best_match.end()
                    ),
                    "evidenceLocator": str(best_seg.get("locator") or "正文"),
                    "evidenceVerified": True,
                    "confidence": 0.82,
                }
            )
            by_category.setdefault(category or "技术知识", []).append(term)

    return found, by_category


def _heuristic_projects(segments: list[dict], tech_names: list[str]) -> list[dict]:
    """Build lightweight project cards from PROJECTS sections when LLM is unavailable."""
    projects: list[dict] = []
    for seg in segments:
        if seg.get("section") != "PROJECTS":
            continue
        lines = [line.strip() for line in str(seg.get("text") or "").splitlines() if line.strip()]
        if not lines:
            continue
        title = lines[0][:80]
        body = "\n".join(lines[1:]) if len(lines) > 1 else lines[0]
        stack = [
            name for name in tech_names if _term_pattern(name).search(seg.get("text", ""))
        ][:12]
        highlights = [line.lstrip("•·-—1234567890.、 ") for line in lines[1:5] if len(line) >= 6]
        projects.append(
            {
                "name": title,
                "role": "",
                "period": "",
                "summary": body[:160],
                "highlights": highlights,
                "techStack": stack,
                "locator": str(seg.get("locator") or "正文"),
            }
        )
    return projects[:8]


def _build_user_prompt(segments: list[dict], max_chars: int) -> str:
    lines: list[str] = ["以下是经过隐私脱敏的简历分段内容，请按要求输出 JSON：", ""]
    total = 0
    for idx, seg in enumerate(segments, 1):
        header = f"[{idx}] ({seg.get('locator', '正文')} | {seg.get('sectionLabel', '正文内容')})"
        body = str(seg.get("text") or "").strip()
        block = f"{header}\n{body}\n"
        if total + len(block) > max_chars:
            remaining = max_chars - total
            if remaining > 200:
                lines.append(block[:remaining])
            break
        lines.append(block)
        total += len(block)
    return "\n".join(lines)


def _clean_str_list(raw, limit: int = 20) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text[:160])
        if len(out) >= limit:
            break
    return out


def extract_resume_structure(
    redacted_segments: list[dict],
    settings: Settings,
    *,
    catalog_nodes: list[dict] | None = None,
    model: ChatModel | None = None,
) -> ResumeExtractionResult:
    """Extract structured resume profile and verified tech points."""
    lexical_points, lexical_skills = _lexical_scan(redacted_segments, catalog_nodes)

    llm_client = model
    if llm_client is None and settings.llm_configured:
        llm_client = ChatModel(settings)

    if llm_client is not None and redacted_segments:
        try:
            prompt = _build_user_prompt(redacted_segments, settings.llm_max_prompt_chars)
            payload = llm_client.complete_json(SYSTEM_PROMPT, prompt)
            return _merge_llm_and_lexical(
                payload,
                redacted_segments,
                lexical_points,
                lexical_skills,
                model_name=llm_client.model,
            )
        except (ModelUnavailable, ModelOutputError) as exc:
            logger.warning("Resume LLM extraction failed, falling back to rules: %s", exc)

    skills_list = [
        {"category": cat, "items": items[:20]}
        for cat, items in list(lexical_skills.items())[:10]
    ]
    tech_names = [item["name"] for item in lexical_points]
    projects = _heuristic_projects(redacted_segments, tech_names)
    summary = (
        f"通过本地规则识别出 {len(lexical_points)} 项技术点"
        + (f"，涵盖 {', '.join(list(lexical_skills.keys())[:4])} 等方向。" if lexical_skills else "。")
    )
    return ResumeExtractionResult(
        structured_profile={
            "summary": summary,
            "skills": skills_list,
            "projects": projects,
            "experiences": [],
        },
        tech_points=lexical_points[:80],
        extraction_mode="RULE_ONLY",
        model_name="",
    )


def _merge_llm_and_lexical(
    payload: dict,
    redacted_segments: list[dict],
    lexical_points: list[dict],
    lexical_skills: dict[str, list[str]],
    *,
    model_name: str,
) -> ResumeExtractionResult:
    raw_skills = payload.get("skills")
    skills: list[dict] = []
    if isinstance(raw_skills, list):
        for entry in raw_skills[:12]:
            if not isinstance(entry, dict):
                continue
            cat = str(entry.get("category") or "核心技能").strip()[:40]
            items = _clean_str_list(entry.get("items"), limit=24)
            if items:
                skills.append({"category": cat, "items": items})
    if not skills and lexical_skills:
        skills = [
            {"category": cat, "items": items[:20]}
            for cat, items in list(lexical_skills.items())[:10]
        ]

    projects: list[dict] = []
    if isinstance(payload.get("projects"), list):
        for entry in payload["projects"][:10]:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()[:100]
            if not name:
                continue
            projects.append(
                {
                    "name": name,
                    "role": str(entry.get("role") or "").strip()[:60],
                    "period": str(entry.get("period") or "").strip()[:60],
                    "summary": str(entry.get("summary") or "").strip()[:300],
                    "highlights": _clean_str_list(entry.get("highlights"), limit=8),
                    "techStack": _clean_str_list(entry.get("techStack"), limit=16),
                    "locator": str(entry.get("locator") or "正文").strip()[:40],
                }
            )

    experiences: list[dict] = []
    if isinstance(payload.get("experiences"), list):
        for entry in payload["experiences"][:10]:
            if not isinstance(entry, dict):
                continue
            role = str(entry.get("role") or "").strip()[:80]
            summary = str(entry.get("summary") or "").strip()[:300]
            if not role and not summary:
                continue
            experiences.append(
                {
                    "role": role or "技术岗位",
                    "period": str(entry.get("period") or "").strip()[:60],
                    "summary": summary,
                    "highlights": _clean_str_list(entry.get("highlights"), limit=8),
                    "techStack": _clean_str_list(entry.get("techStack"), limit=16),
                    "locator": str(entry.get("locator") or "正文").strip()[:40],
                }
            )

    merged_points: list[dict] = []
    seen_names: set[str] = set()

    if isinstance(payload.get("techPoints"), list):
        for entry in payload["techPoints"][:100]:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()[:80]
            if not name or name.lower() in seen_names:
                continue
            quote = str(entry.get("evidenceQuote") or "").strip()
            locator = str(entry.get("evidenceLocator") or "正文").strip()[:40]
            verified, final_quote, final_locator = _verify_quote(
                quote, name, locator, redacted_segments
            )
            if not verified:
                # Drop ungrounded hallucinations that don't appear in the resume at all.
                continue
            raw_ctx = str(entry.get("contextType") or "SKILL").strip().upper()
            ctx = raw_ctx if raw_ctx in {"PROJECT", "EXPERIENCE", "SKILL"} else "SKILL"
            try:
                conf = float(entry.get("confidence", 0.9))
            except (TypeError, ValueError):
                conf = 0.9
            seen_names.add(name.lower())
            merged_points.append(
                {
                    "id": str(uuid4()),
                    "name": name,
                    "category": str(entry.get("category") or "技术知识").strip()[:40],
                    "contextType": ctx,
                    "projectName": str(entry.get("projectName") or "").strip()[:100],
                    "evidenceQuote": final_quote,
                    "evidenceLocator": final_locator,
                    "evidenceVerified": True,
                    "confidence": round(max(0.1, min(1.0, conf)), 2),
                }
            )

    # Supplement only with unambiguous curated tech terms that are not already
    # mentioned inside any LLM-extracted tech point (prevents noisy duplicate or
    # out-of-context short terms from catalog-wide scanning).
    curated_keys = {term.lower() for term, _ in COMMON_TECH_TERMS}
    combined_llm_names = " ".join(p["name"] for p in merged_points).lower()
    for point in lexical_points:
        key = str(point.get("name") or "").strip().lower()
        if (
            key
            and key in curated_keys
            and key not in seen_names
            and key not in NOISE_LEXICAL_TERMS
            and not _term_pattern(key).search(combined_llm_names)
        ):
            seen_names.add(key)
            merged_points.append(point)

    summary_text = str(payload.get("summary") or "").strip()[:400]
    if not summary_text:
        summary_text = f"识别出 {len(merged_points)} 项技术点与 {len(projects)} 段项目经历。"

    return ResumeExtractionResult(
        structured_profile={
            "summary": summary_text,
            "skills": skills,
            "projects": projects,
            "experiences": experiences,
        },
        tech_points=merged_points[:100],
        extraction_mode="LLM+RULE",
        model_name=model_name,
    )
