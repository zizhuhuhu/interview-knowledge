"""Document-scoped teaching outline: core subjects own their internal details.

The planner is read-only. It derives CORE/DETAIL/SHARED/UNRESOLVED roles from
existing knowledge identities, semantic-key namespaces and document headings. It
never invents facts, never writes to MySQL or Neo4j and never calls a model, so
it can run as a dry-run report before any repair or regeneration.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import defer

from app.config import PROJECT_DIR
from app.models import Document, KnowledgeCandidate
from app.outline import chapter_contexts

DEFAULT_OUTPUT_DIR = PROJECT_DIR / "outputs" / "learning-outline"

ROLE_CORE = "CORE"
ROLE_DETAIL = "DETAIL"
ROLE_SHARED = "SHARED"
ROLE_UNRESOLVED = "UNRESOLVED"

GROUP_SHARED = "公共基础"
GROUP_OTHER = "其它知识"
GROUP_ORDER = {GROUP_SHARED: 0, "集合框架": 1, "List": 2, "Map": 3, "Set": 4, "队列": 5}
TOPIC_GROUPS = {"list": "List", "map": "Map", "set": "Set", "queue": "队列", "队列": "队列"}

JAVA_UTIL = "java:java.util."
JAVA_LANG_CONTRACT = "java:java.lang.object."
SUPPORT_NAMESPACES = {"math", "ds"}

HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
HEADING_NUMBER = re.compile(r"^\s*\d+\s*[.、．]\s*")
CLASS_TOKEN = re.compile(r"[A-Z][A-Za-z0-9_]*")
ROLE_ORDER = {ROLE_CORE: 0, ROLE_DETAIL: 1, ROLE_SHARED: 2, ROLE_UNRESOLVED: 3}


@dataclass
class Unit:
    id: str
    parent_id: str | None
    kind: str
    title: str
    order: int
    subject_key: str | None = None
    knowledge_id: str | None = None
    source_segment_index: int | None = None


@dataclass
class Membership:
    knowledge_id: str
    name: str
    role: str
    primary_unit_id: str | None
    reason_codes: list[str] = field(default_factory=list)
    group: str = ""
    topic: str = ""
    section_path: str = ""


@dataclass
class Outline:
    groups: list[Unit] = field(default_factory=list)
    subjects: list[Unit] = field(default_factory=list)
    sections: list[Unit] = field(default_factory=list)
    memberships: list[Membership] = field(default_factory=list)
    missing: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "groups": [_unit_dict(unit) for unit in self.groups],
            "subjects": [_unit_dict(unit) for unit in self.subjects],
            "sections": [_unit_dict(unit) for unit in self.sections],
            "memberships": [_membership_dict(item) for item in self.memberships],
            "missingCoreSubjects": self.missing,
            "conflicts": self.conflicts,
        }


def _unit_dict(unit: Unit) -> dict[str, Any]:
    return {
        "id": unit.id,
        "parentId": unit.parent_id,
        "kind": unit.kind,
        "title": unit.title,
        "order": unit.order,
        "subjectKey": unit.subject_key,
        "knowledgeId": unit.knowledge_id,
        "sourceSegmentIndex": unit.source_segment_index,
    }


def _membership_dict(item: Membership) -> dict[str, Any]:
    return {
        "knowledgeId": item.knowledge_id,
        "name": item.name,
        "role": item.role,
        "primaryUnitId": item.primary_unit_id,
        "reasonCodes": item.reason_codes,
        "group": item.group,
        "topic": item.topic,
        "sectionPath": item.section_path,
    }


def compact(value: str) -> str:
    return re.sub(r"\s+", "", re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", value)).casefold()


def text_revision_hash(segments: Iterable[dict]) -> str:
    """Identity of the stored document text, so a stale outline can be detected."""

    digest = hashlib.sha256()
    for segment in segments:
        digest.update(
            f"{segment.get('index')}\x1f{segment.get('text', '')}\x1e".encode("utf-8")
        )
    return digest.hexdigest()


def java_target(key: str) -> tuple[str, str] | None:
    """Split a java.util semantic key into (subjectKey, member).

    ``java:java.util.hashmap.putval`` -> (``java:java.util.hashmap``, ``putval``)
    ``java:java.util.linkedhashmap`` -> (``java:java.util.linkedhashmap``, ``""``)

    The dot boundary keeps ConcurrentHashMap/LinkedHashMap out of the HashMap
    namespace even though their names contain "hashmap".
    """

    if not key.startswith(JAVA_UTIL):
        return None
    base = JAVA_UTIL
    parts = key[len(JAVA_UTIL) :].split(".")
    if parts and parts[0] == "concurrent":
        base = JAVA_UTIL + "concurrent."
        parts = parts[1:]
    if not parts or not parts[0]:
        return None
    return base + parts[0], ".".join(parts[1:])


def support_namespace(key: str) -> str:
    """Return a reason code for keys that are generic foundations, not subjects."""

    if not key:
        return ""
    if key.startswith(JAVA_LANG_CONTRACT):
        return "LANGUAGE_CONTRACT"
    namespace = key.split(":", 1)[0]
    if namespace in SUPPORT_NAMESPACES:
        return "SUPPORT_NAMESPACE"
    if not key.startswith(JAVA_UTIL):
        return "GENERIC_NAMESPACE"
    return ""


def group_for_topic(topic: str) -> str:
    found = TOPIC_GROUPS.get(topic.casefold(), "") or TOPIC_GROUPS.get(topic, "")
    if found:
        return found
    return "集合框架" if topic in ("引言", "前言") else ""


def group_for_chapter(topic: str) -> str:
    return group_for_topic(topic)


def name_pattern(name: str) -> re.Pattern[str]:
    """Whole-word match so List never matches ArrayList and HashMap not LinkedHashMap."""

    return re.compile(
        r"(?<![0-9A-Za-z])" + re.escape(name) + r"(?![0-9A-Za-z])", re.IGNORECASE
    )


def is_type_name(name: str) -> bool:
    """fail-fast is a mechanism, not a type; HashMap/RandomAccess are type names."""

    return bool(name) and (name[0].isupper() or ord(name[0]) > 0x7F)


def heading_titles(
    segments: Iterable[dict],
    name: str = "",
    contexts: dict[int, list[dict]] | None = None,
) -> list[dict[str, Any]]:
    """Headings mentioning a name, in document order, without fenced code."""

    pattern = name_pattern(name) if name else None
    found: list[dict[str, Any]] = []
    fence = ""
    for segment in segments:
        index = segment.get("index", 0)
        offset = 0
        spans = (contexts or {}).get(index) or []
        for line in segment.get("text", "").splitlines(keepends=True):
            stripped = line.strip()
            marker = re.match(r"^(`{3,}|~{3,})", stripped)
            if marker:
                token = marker[1]
                fence = "" if fence and token[0] == fence[0] else (token if not fence else fence)
                offset += len(line)
                continue
            if fence:
                offset += len(line)
                continue
            heading = HEADING.match(line)
            if not heading:
                offset += len(line)
                continue
            title = HEADING_NUMBER.sub("", heading.group(2).replace("🌟", "")).strip()
            chapter = next(
                (span["topic"] for span in reversed(spans) if span["offset"] <= offset),
                spans[0]["topic"] if spans else "",
            )
            if not pattern or pattern.search(title):
                found.append(
                    {
                        "segmentIndex": index,
                        "level": len(heading.group(1)),
                        "title": title,
                        "chapter": chapter,
                        "line": stripped,
                    }
                )
            offset += len(line)
    return found


def display_name(
    subject_key: str, nodes: dict[str, dict], segments: Iterable[dict] = ()
) -> str:
    """Prefer a real knowledge name; otherwise read the class spelling from the text."""

    for node in nodes.values():
        if (node.get("key") or node.get("semanticKey")) == subject_key and node.get("name"):
            return str(node["name"])
    slug = subject_key.rsplit(".", 1)[-1]
    for segment in segments:
        for token in CLASS_TOKEN.findall(segment.get("text", "")):
            if token.casefold() == slug.casefold():
                return token
    return slug


def _section_slug(title: str) -> str:
    slug = compact(title)[:48]
    return slug or "section"


def _locate_topic(
    name: str, segments: list[dict], contexts: dict[int, list[dict]]
) -> tuple[str, int | None]:
    """Chapter whose text first names the concept; a fallback for stale topics."""

    if not name:
        return "", None
    pattern = name_pattern(name)
    for segment in segments:
        found = pattern.search(segment.get("text", ""))
        if not found:
            continue
        spans = contexts.get(segment.get("index", 0)) or []
        context = next(
            (span for span in reversed(spans) if span["offset"] <= found.start()),
            spans[0] if spans else None,
        )
        if context and context.get("topic"):
            return str(context["topic"]), segment.get("index")
    return "", None


def _domain_policy(document: Document) -> dict[str, Any] | None:
    name = Path(document.name or "").stem.casefold()
    if name not in {"mysql", "redis"}:
        return None
    path = Path(__file__).parent / "learning_outline_policies" / f"{name}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _heading_matches(title: str, token: str) -> bool:
    token = unicodedata.normalize("NFKC", str(token or "")).strip()
    title = unicodedata.normalize("NFKC", title)
    if len(compact(token)) < 2:
        return False
    if re.fullmatch(r"[A-Za-z0-9_ .()+-]+", token):
        return bool(
            re.search(
                r"(?<![A-Za-z0-9])" + re.escape(token) + r"(?![A-Za-z0-9])",
                title,
                re.IGNORECASE,
            )
        )
    return token.casefold() in title.casefold()


def _plan_domain(
    document: Document,
    nodes: list[dict],
    candidates: list[KnowledgeCandidate],
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Build a domain curriculum from existing concepts and the source's chapter map."""

    segments = list(document.segments or [])
    _chapters, contexts = chapter_contexts(
        segments,
        getattr(document, "original_name", "") or getattr(document, "name", ""),
    )
    headings = [
        item
        for item in heading_titles(segments, "", contexts)
        if int(item.get("level", 0)) >= 3
    ]
    by_id = {
        node["id"]: {
            "id": node["id"],
            "name": node.get("name") or "",
            "key": node.get("semanticKey") or "",
            "topic": node.get("topic") or "",
        }
        for node in nodes
    }
    subjects_config = list(policy.get("subjects") or [])
    subject_by_key = {
        str(item["semanticKey"]).casefold(): item for item in subjects_config
    }
    groups_config = list(policy.get("groups") or [])
    group_ids = {
        title: f"group:{compact(title) or 'other'}" for title in groups_config
    }
    groups = [
        Unit(
            id=group_ids[title],
            parent_id=None,
            kind="GROUP",
            title=title,
            order=index,
        )
        for index, title in enumerate(groups_config)
    ]
    subjects: list[Unit] = []
    subject_nodes: dict[str, dict] = {}
    for config in subjects_config:
        key = str(config["semanticKey"])
        anchor = next(
            (node for node in by_id.values() if node["key"].casefold() == key.casefold()),
            None,
        )
        subject_nodes[key.casefold()] = anchor or {}
        group = str(config["group"])
        if group not in group_ids:
            group_ids[group] = f"group:{compact(group) or 'other'}"
            groups.append(
                Unit(
                    id=group_ids[group],
                    parent_id=None,
                    kind="GROUP",
                    title=group,
                    order=len(groups),
                )
            )
        subjects.append(
            Unit(
                id=f"subject:{key}",
                parent_id=group_ids[group],
                kind="SUBJECT",
                title=str(config["title"]),
                order=len(subjects),
                subject_key=key,
                knowledge_id=anchor["id"] if anchor else None,
            )
        )

    topic_map = {
        str(topic): str(key).casefold()
        for topic, key in (policy.get("topicMap") or {}).items()
    }
    key_map = {
        str(key).casefold(): str(target).casefold()
        for key, target in (policy.get("keyMap") or {}).items()
    }
    default_key = str(
        policy.get("defaultSubjectKey")
        or (subjects_config[0]["semanticKey"] if subjects_config else "")
    ).casefold()
    group_by_subject = {
        str(item["semanticKey"]).casefold(): str(item["group"])
        for item in subjects_config
    }
    targets: dict[str, str] = {}
    for node in by_id.values():
        key = node["key"].casefold()
        target = (
            key
            if key in subject_by_key
            else key_map.get(key)
            or topic_map.get(node["topic"], default_key)
        )
        if target not in subject_by_key:
            target = default_key
        if target in subject_by_key:
            targets[node["id"]] = target

    if len(targets) < len(by_id) and GROUP_OTHER not in group_ids:
        group_ids[GROUP_OTHER] = f"group:{compact(GROUP_OTHER)}"
        groups.append(
            Unit(
                id=group_ids[GROUP_OTHER],
                parent_id=None,
                kind="GROUP",
                title=GROUP_OTHER,
                order=len(groups),
            )
        )

    members_by_subject: dict[str, list[dict]] = {
        key: [] for key in subject_by_key
    }
    memberships: list[Membership] = []
    for node in by_id.values():
        target = targets.get(node["id"])
        if not target:
            memberships.append(
                Membership(
                    knowledge_id=node["id"],
                    name=node["name"],
                    role=ROLE_UNRESOLVED,
                    primary_unit_id=group_ids.get(GROUP_OTHER) or "",
                    reason_codes=["NO_DOMAIN_ROUTE"],
                    group=GROUP_OTHER,
                    topic=node["topic"],
                )
            )
            continue
        members_by_subject[target].append(node)
        is_anchor = node["key"].casefold() == target
        memberships.append(
            Membership(
                knowledge_id=node["id"],
                name=node["name"],
                role=ROLE_CORE if is_anchor else ROLE_DETAIL,
                primary_unit_id=f"subject:{next(item['semanticKey'] for item in subjects_config if str(item['semanticKey']).casefold() == target)}",
                reason_codes=["DOMAIN_SUBJECT_ANCHOR"] if is_anchor else ["DOMAIN_CURRICULUM", node["topic"]],
                group=group_by_subject[target],
                topic=node["topic"],
            )
        )

    # Headings are assigned to the most specific subject evidence. The source
    # chapter supplies a fallback, while question wording and member concepts
    # split broad chapters such as Redis high availability and cache design.
    section_buckets: dict[str, list[dict]] = {key: [] for key in subject_by_key}
    for heading in headings:
        title = str(heading["title"])
        chapter = str(heading.get("chapter") or "")
        fallback = topic_map.get(chapter, default_key)
        scores: dict[str, int] = {}
        for config in subjects_config:
            key = str(config["semanticKey"]).casefold()
            explicit = [
                str(token)
                for token in config.get("headingKeywords", [])
                if _heading_matches(title, str(token))
            ]
            score = max((100 + len(compact(token)) for token in explicit), default=0)
            for member in members_by_subject.get(key, []):
                token = member["name"]
                # Very short/common identifiers (IN, EX, SET, SQL, Redis) are
                # useful concepts but too broad to route a question heading.
                if len(compact(token)) < 4 or compact(token) in {
                    "redis", "mysql", "sql", "list", "map", "set", "hash"
                }:
                    continue
                if _heading_matches(title, token):
                    score = max(score, 10 + len(compact(token)))
            if key == fallback:
                score += 1
            if score:
                scores[key] = score
        target = max(scores, key=scores.get) if scores else fallback
        if target not in subject_by_key:
            continue
        section_buckets[target].append(heading)

    sections: list[Unit] = []
    for config in subjects_config:
        key = str(config["semanticKey"])
        for index, heading in enumerate(section_buckets[key.casefold()]):
            sections.append(
                Unit(
                    id=f"section:{key}:{heading['segmentIndex']}:{index}:{_section_slug(heading['title'])}",
                    parent_id=f"subject:{key}",
                    kind="SECTION",
                    title=str(heading["title"]),
                    order=int(heading["segmentIndex"]) * 100 + index,
                    subject_key=key,
                    source_segment_index=int(heading["segmentIndex"]),
                )
            )

    missing: list[dict[str, Any]] = []
    for config in subjects_config:
        key = str(config["semanticKey"])
        if subject_nodes[key.casefold()]:
            continue
        details = members_by_subject[key.casefold()]
        if not details:
            continue
        missing.append(
            {
                "subjectKey": key,
                "displayName": str(config.get("anchorName") or config["title"]),
                "evidenceName": str(config.get("evidenceName") or config.get("anchorName") or config["title"]),
                "memberKnowledgeIds": sorted(item["id"] for item in details),
                "memberNames": sorted(item["name"] for item in details),
                "sectionTitles": [
                    item["title"] for item in section_buckets[key.casefold()]
                ],
                "evidence": [],
                "reasonCodes": ["DOMAIN_SUBJECT_ANCHOR_MISSING"],
            }
        )

    conflicts: list[dict[str, str]] = []
    assigned = {item.knowledge_id for item in memberships}
    for node in by_id.values():
        if node["id"] not in assigned:
            conflicts.append(
                {
                    "code": "MEMBER_WITHOUT_HOME",
                    "subjectKey": node["key"],
                    "detail": f"{node['name']} 没有默认学习归属",
                }
            )
    for candidate in candidates:
        identifier = candidate.created_knowledge_id or candidate.matched_id
        if candidate.status == "APPROVED" and identifier and identifier not in by_id:
            conflicts.append(
                {
                    "code": "CANDIDATE_WITHOUT_MEMBERSHIP",
                    "subjectKey": identifier,
                    "detail": f"候选 {candidate.name} 已通过，但不在文档知识成员中",
                }
            )

    roles: dict[str, int] = {}
    for membership in memberships:
        roles[membership.role] = roles.get(membership.role, 0) + 1
    memberships.sort(
        key=lambda item: (
            ROLE_ORDER.get(item.role, 9),
            item.group,
            item.name.casefold(),
        )
    )
    return {
        "generatedAt": datetime.now(UTC).isoformat(),
        "document": {
            "id": document.id,
            "name": document.name,
            "scope": document.scope,
            "segments": document.segment_count,
            "knowledge": len(document.knowledge_ids or []),
        },
        "counts": {
            "knowledge": len(document.knowledge_ids or []),
            "subjects": len(subjects),
            "sections": len(sections),
            "missingCoreSubjects": len(missing),
            "roles": roles,
            "conflicts": len(conflicts),
        },
        "groups": [_unit_dict(unit) for unit in groups],
        "subjects": [_unit_dict(unit) for unit in subjects],
        "sections": [_unit_dict(unit) for unit in sections],
        "memberships": [_membership_dict(item) for item in memberships],
        "missingCoreSubjects": missing,
        "conflicts": conflicts,
    }


def plan(
    document: Document,
    nodes: list[dict],
    candidates: list[KnowledgeCandidate],
) -> dict[str, Any]:
    """Build the document outline without touching storage."""

    domain_policy = _domain_policy(document)
    if domain_policy:
        return _plan_domain(document, nodes, candidates, domain_policy)

    segments = list(document.segments or [])
    _chapters, contexts = chapter_contexts(
        segments,
        getattr(document, "original_name", "") or getattr(document, "name", ""),
    )
    by_id = {
        node["id"]: {
            "id": node["id"],
            "name": node.get("name") or "",
            "key": node.get("semanticKey") or "",
            "topic": node.get("topic") or "",
        }
        for node in nodes
    }
    outline = Outline()

    group_ids: dict[str, str] = {}

    def group_unit(title: str) -> str:
        if title not in group_ids:
            group_ids[title] = f"group:{compact(title) or 'other'}"
            outline.groups.append(
                Unit(
                    id=group_ids[title],
                    parent_id=None,
                    kind="GROUP",
                    title=title,
                    order=GROUP_ORDER.get(title, 90),
                )
            )
        return group_ids[title]

    subject_units: dict[str, Unit] = {}
    subject_members: dict[str, list[dict]] = {}
    centers: dict[str, dict] = {}
    shared_nodes: list[tuple[dict, str]] = []
    unresolved_nodes: list[tuple[dict, str]] = []

    # 1. Semantic-key namespaces: a type centre owns the dotted members below it.
    for node in by_id.values():
        key = node["key"]
        target = java_target(key) if key else None
        if target and target[1]:
            subject_members.setdefault(target[0], []).append(node)
        elif target and is_type_name(node["name"]):
            centers[target[0]] = node
        elif key and support_namespace(key):
            shared_nodes.append((node, support_namespace(key)))
        elif target:
            shared_nodes.append((node, "CONCEPT_NOT_A_TYPE"))
        elif key:
            shared_nodes.append((node, "GENERIC_NAMESPACE"))
        else:
            unresolved_nodes.append((node, "NO_SEMANTIC_KEY"))

    for subject_key, node in sorted(centers.items()):
        members = subject_members.get(subject_key, [])
        name = node["name"] or display_name(subject_key, by_id, segments)
        located, _index = _locate_topic(name, segments, contexts)
        if not members and not heading_titles(segments, name) and not located:
            unresolved_nodes.append((node, "CONCEPT_WITHOUT_SECTION"))
            outline.conflicts.append(
                {
                    "code": "CONCEPT_WITHOUT_SECTION",
                    "subjectKey": subject_key,
                    "detail": f"{name} 既无独立章节也无内部细节，暂不当作主体",
                }
            )
            continue
        subject_units[subject_key] = Unit(
            id=f"subject:{subject_key}",
            parent_id=None,
            kind="SUBJECT",
            title=name,
            order=len(subject_units),
            subject_key=subject_key,
            knowledge_id=node["id"],
        )

    # 2. Details whose subject has no member are a repair target, never a silent merge.
    for subject_key, members in sorted(subject_members.items()):
        if subject_key in centers:
            continue
        name = display_name(subject_key, by_id, segments)
        headings = heading_titles(segments, name)
        if len(members) < 2 and not headings:
            for member in members:
                unresolved_nodes.append((member, "NAMESPACE_WITHOUT_CENTRE"))
            outline.conflicts.append(
                {
                    "code": "AMBIGUOUS_NAMESPACE",
                    "subjectKey": subject_key,
                    "detail": f"{name} 只有一个成员且原文没有独立章节，暂不新建主体",
                }
            )
            continue
        evidence: list[dict[str, Any]] = []
        pattern = name_pattern(name)
        for segment in segments:
            text = segment.get("text", "")
            found = pattern.search(text)
            if not found:
                continue
            evidence.append(
                {
                    "segmentIndex": segment.get("index"),
                    "quote": text[max(0, found.start() - 40) : found.end() + 160].strip(),
                }
            )
            if len(evidence) >= 2:
                break
        outline.missing.append(
            {
                "subjectKey": subject_key,
                "displayName": name,
                "memberKnowledgeIds": sorted(member["id"] for member in members),
                "memberNames": sorted(member["name"] for member in members),
                "sectionTitles": [heading["title"] for heading in headings],
                "evidence": evidence,
                "reasonCodes": ["DETAILS_WITHOUT_CENTRE"],
            }
        )
        outline.conflicts.append(
            {
                "code": "CORE_SUBJECT_MISSING",
                "subjectKey": subject_key,
                "detail": f"{name} 有 {len(members)} 个内部细节，但文档成员中没有该主体本身",
            }
        )
        subject_units[subject_key] = Unit(
            id=f"subject:{subject_key}",
            parent_id=None,
            kind="SUBJECT",
            title=name,
            order=len(subject_units),
            subject_key=subject_key,
        )

    # The overview questions that precede the first chapter belong to the framework group.
    first_chapter = next(
        (
            index
            for index in sorted(contexts)
            if any(span["topic"] for span in contexts[index])
        ),
        None,
    )

    def subject_group(title: str, topic: str) -> str:
        group = group_for_chapter(topic)
        if group:
            return group
        named = heading_titles(segments, title, contexts)
        if named:
            if named[0]["chapter"]:
                return group_for_chapter(named[0]["chapter"]) or GROUP_OTHER
            if first_chapter is not None and int(named[0]["segmentIndex"]) < first_chapter:
                return "集合框架"
        located, _index = _locate_topic(title, segments, contexts)
        return group_for_chapter(located) or GROUP_OTHER

    # 3. Roles, groups and a single default home for every document member.
    for subject_key, unit in subject_units.items():
        members = subject_members.get(subject_key, [])
        topic = ""
        if unit.knowledge_id and unit.knowledge_id in by_id:
            topic = by_id[unit.knowledge_id]["topic"]
        if not topic and members:
            topic = members[0]["topic"]
        group = subject_group(unit.title, topic)
        unit.parent_id = group_unit(group)
        memberships: list[Membership] = []
        if unit.knowledge_id and unit.knowledge_id in by_id:
            memberships.append(
                Membership(
                    knowledge_id=unit.knowledge_id,
                    name=unit.title,
                    role=ROLE_CORE,
                    primary_unit_id=unit.id,
                    reason_codes=["SUBJECT_CENTRE"],
                    group=group,
                    topic=topic,
                )
            )
        for member in members:
            memberships.append(
                Membership(
                    knowledge_id=member["id"],
                    name=member["name"],
                    role=ROLE_DETAIL,
                    primary_unit_id=unit.id,
                    reason_codes=["SEMANTIC_KEY_NAMESPACE", subject_key],
                    group=group,
                    topic=member["topic"],
                )
            )
        outline.memberships.extend(memberships)
        outline.subjects.append(unit)

        headings = heading_titles(segments, unit.title)
        for heading in headings:
            outline.sections.append(
                Unit(
                    id=f"section:{subject_key}:{_section_slug(heading['title'])}",
                    parent_id=unit.id,
                    kind="SECTION",
                    title=heading["title"],
                    order=int(heading["segmentIndex"]),
                    subject_key=subject_key,
                )
            )

    # 4. Shared foundations stay outside subject ownership but remain members.
    shared_group = group_unit(GROUP_SHARED)
    for node, reason in shared_nodes:
        outline.memberships.append(
            Membership(
                knowledge_id=node["id"],
                name=node["name"],
                role=ROLE_SHARED,
                primary_unit_id=shared_group,
                reason_codes=[reason],
                group=GROUP_SHARED,
                topic=node["topic"],
            )
        )

    # 5. Whatever no rule explained keeps an explicit, reported home.
    other_group = group_unit(GROUP_OTHER)
    for node, reason in unresolved_nodes:
        outline.memberships.append(
            Membership(
                knowledge_id=node["id"],
                name=node["name"],
                role=ROLE_UNRESOLVED,
                primary_unit_id=other_group,
                reason_codes=[reason],
                group=GROUP_OTHER,
                topic=node["topic"],
            )
        )

    outline.conflicts.extend(_conflicts(by_id, candidates, outline))
    return _report(document, outline)


def _conflicts(
    by_id: dict[str, dict],
    candidates: list[KnowledgeCandidate],
    outline: Outline,
) -> list[dict[str, str]]:
    conflicts: list[dict[str, str]] = []
    for candidate in candidates:
        identifier = candidate.created_knowledge_id or candidate.matched_id
        if candidate.status != "APPROVED" or not identifier:
            continue
        if identifier not in by_id:
            conflicts.append(
                {
                    "code": "CANDIDATE_WITHOUT_MEMBERSHIP",
                    "subjectKey": identifier,
                    "detail": f"候选 {candidate.name} 已通过，但不在文档知识成员中",
                }
            )
    assigned = {membership.knowledge_id: membership for membership in outline.memberships}
    for node in by_id.values():
        membership = assigned.get(node["id"])
        if membership is None:
            conflicts.append(
                {
                    "code": "MEMBER_WITHOUT_HOME",
                    "subjectKey": node["id"],
                    "detail": f"{node['name']} 没有默认学习归属",
                }
            )
        elif (
            membership.role in (ROLE_CORE, ROLE_DETAIL)
            and node["topic"] not in ("", "待归类")
            and membership.group != node["topic"]
        ):
            conflicts.append(
                {
                    "code": "TOPIC_OVERRIDDEN",
                    "subjectKey": node["id"],
                    "detail": f"{node['name']} 原主题 {node['topic']} 归入 {membership.group}",
                }
            )
    for name in sorted({unit.title for unit in outline.subjects}):
        units = [unit for unit in outline.subjects if unit.title == name]
        if len(units) > 1:
            conflicts.append(
                {
                    "code": "DUPLICATE_SUBJECT_NAME",
                    "subjectKey": name,
                    "detail": f"{name} 有 {len(units)} 个主体单位",
                }
            )
    return conflicts


def _report(document: Document, outline: Outline) -> dict[str, Any]:
    roles: dict[str, int] = {}
    for membership in outline.memberships:
        roles[membership.role] = roles.get(membership.role, 0) + 1
    outline.memberships.sort(
        key=lambda m: (ROLE_ORDER.get(m.role, 9), m.group, m.name.casefold())
    )
    outline.subjects.sort(key=lambda unit: (unit.title.casefold(), unit.id))
    outline.sections.sort(key=lambda unit: (unit.subject_key or "", unit.order))
    outline.groups.sort(key=lambda unit: unit.order)
    return {
        "generatedAt": datetime.now(UTC).isoformat(),
        "document": {
            "id": document.id,
            "name": document.name,
            "scope": document.scope,
            "segments": document.segment_count,
            "knowledge": len(document.knowledge_ids or []),
        },
        "counts": {
            "knowledge": len(document.knowledge_ids or []),
            "subjects": len(outline.subjects),
            "sections": len(outline.sections),
            "missingCoreSubjects": len(outline.missing),
            "roles": roles,
            "conflicts": len(outline.conflicts),
        },
        **outline.as_dict(),
    }


def _load_nodes(graph, knowledge_ids: list[str]) -> list[dict]:
    if not knowledge_ids:
        return []
    with graph.driver.session(database=graph.database) as session:
        return [
            dict(record)
            for record in session.run(
                "MATCH (n:Knowledge) WHERE n.id IN $ids "
                "RETURN n.id AS id, n.name AS name, n.semanticKey AS semanticKey, "
                "n.topic AS topic ORDER BY n.name",
                ids=knowledge_ids,
            )
        ]


def _load_candidates(session, document_id: str) -> list[KnowledgeCandidate]:
    return list(
        session.scalars(
            select(KnowledgeCandidate).where(
                KnowledgeCandidate.document_id == document_id,
                KnowledgeCandidate.kind == "CONCEPT",
            )
        ).all()
    )


def build(document_id: str) -> dict[str, Any]:
    """Load one document and return its planning report."""

    from app.config import get_settings
    from app.db.mysql import MySQLDatabase
    from app.db.neo4j import Neo4jDatabase

    settings = get_settings()
    mysql = MySQLDatabase(settings)
    neo4j = Neo4jDatabase(settings)
    try:
        with mysql.session_factory() as session:
            document = session.scalars(
                select(Document)
                .options(defer(Document.segments))
                .where(Document.id == document_id)
            ).first()
            if document is None or document.deleted_at is not None:
                raise SystemExit(f"文档不存在或已删除: {document_id}")
            candidates = _load_candidates(session, document.id)
            nodes = _load_nodes(neo4j, list(document.knowledge_ids or []))
            return plan(document, nodes, candidates)
    finally:
        mysql.close()
        neo4j.close()


def write(report: dict[str, Any], output: Path = None) -> Path:
    target = output or DEFAULT_OUTPUT_DIR / f"{report['document']['id']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return target


def _persist(document_id: str, report: dict[str, Any], activate_outline: bool) -> None:
    """Write the snapshot (and optionally activate it) in one transaction."""

    from sqlalchemy import select
    from sqlalchemy.orm import defer

    from app.config import get_settings
    from app.db.mysql import MySQLDatabase
    from app.learning_outline_store import activate, save
    from app.models import Document

    settings = get_settings()
    database = MySQLDatabase(settings)
    try:
        with database.session_factory() as session:
            document = session.scalars(
                select(Document)
                .options(defer(Document.segments))
                .where(Document.id == document_id)
            ).first()
            if document is None:
                raise SystemExit(f"文档不存在: {document_id}")
            outline, created = save(session, document, report)
            if activate_outline:
                activate(session, document, outline)
            session.commit()
            state = "已激活" if activate_outline else "未激活"
            action = "新增" if created else "复用相同"
            print(
                f"  {action}组织快照 v{outline.outline_version} · "
                f"{outline.input_hash[:12]}（{state}）"
            )
    finally:
        database.close()


def run(
    document_id: str,
    output: str = "",
    apply_writes: bool = False,
    activate_outline: bool = False,
) -> int:
    report = build(document_id)
    path = write(report, Path(output) if output else None)
    counts = report["counts"]
    roles = counts["roles"]
    print(f"文档 {report['document']['name']} · 知识 {counts['knowledge']}")
    print(
        "  主体 {subjects} · 章节 {sections} · 核心 {core} · 细节 {detail} · 共享 {shared} · 待定 {unresolved}".format(
            subjects=counts["subjects"],
            sections=counts["sections"],
            core=roles.get(ROLE_CORE, 0),
            detail=roles.get(ROLE_DETAIL, 0),
            shared=roles.get(ROLE_SHARED, 0),
            unresolved=roles.get(ROLE_UNRESOLVED, 0),
        )
    )
    for missing in report["missingCoreSubjects"]:
        print(
            f"  缺少主体 {missing['displayName']}（细节 {len(missing['memberKnowledgeIds'])}，"
            f"章节 {len(missing['sectionTitles'])}，证据 {len(missing['evidence'])}）"
        )
    for conflict in report["conflicts"]:
        if conflict["code"] != "TOPIC_OVERRIDDEN":
            print(f"  {conflict['code']}: {conflict['detail']}")
    if apply_writes or activate_outline:
        _persist(document_id, report, activate_outline)
    print(f"  报告 {path}")
    return 0

