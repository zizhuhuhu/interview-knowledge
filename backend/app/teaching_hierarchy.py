"""Build the same document-scoped hierarchy for the directory and lesson generation."""

from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import re

from sqlalchemy import select

from app.models import KnowledgeCandidate

_POLICY = Path(__file__).parent / "learning_outline_policies" / "hierarchy.json"


@lru_cache(maxsize=1)
def placement_policy():
    data = json.loads(_POLICY.read_text(encoding="utf-8"))
    parents = {}
    for parent, dimensions in data["branches"].items():
        for dimension, children in dimensions.items():
            for child in children:
                if child in parents:
                    raise ValueError(f"Duplicate teaching parent for {child}")
                parents[child] = (parent, dimension)
    return data["groups"], parents


def _source_says_part_of(text: str, child: str, parent: str) -> bool:
    child, parent = re.escape(child), re.escape(parent)
    return bool(re.search(
        rf"{child}[，, ]*(?:是|属于)[^。；\n]{{0,12}}{parent}(?:的)?(?:组成部分|一部分|组成)"
        rf"|{parent}[，, ]*(?:由|包含)[^。；\n]{{0,25}}{child}",
        text,
        re.IGNORECASE,
    ))


def _facts(graph, ids, relation_ids):
    def read_facts(tx):
        nodes = [
            dict(row) for row in tx.run(
                "MATCH (n:Knowledge) WHERE n.id IN $ids AND n.status='PUBLISHED' "
                "RETURN n.id AS id, n.semanticKey AS semanticKey, n.name AS name, n.topic AS topic",
                ids=ids,
            )
        ] if ids else []
        edges = [
            dict(row) for row in tx.run(
                "MATCH (child:Knowledge)-[r:PART_OF]->(parent:Knowledge) "
                "WHERE r.id IN $relation_ids AND r.status='PUBLISHED' "
                "RETURN r.id AS id, child.id AS child, parent.id AS parent",
                relation_ids=relation_ids,
            )
        ] if relation_ids else []
        return nodes, edges
    return graph.read(read_facts) if ids or relation_ids else ([], [])


def _set_parent(units, child, parent, dimension, reason):
    # A source relation can be reciprocal or wrong. The teaching tree stays acyclic.
    ancestor = parent
    while ancestor:
        if ancestor == child:
            return False
        ancestor = units[ancestor].get("parentUnitId")
    units[child].update(parentUnitId=parent, dimensionId=dimension, placementReason=reason)
    return True


def _fallback_outline(nodes, groups_by_key):
    units, memberships, groups = [], [], {}
    for node in sorted(nodes, key=lambda item: (item.get("topic") or "", item["name"].casefold())):
        key = node.get("semanticKey") or node["id"]
        group = groups_by_key.get(key) or node.get("topic") or "其它知识"
        if group not in groups:
            group_id = f"topic:{group}"
            groups[group] = group_id
            units.append(dict(unitId=group_id, parentUnitId=None, kind="GROUP", title=group, order=len(groups)))
        unit_id = f"topic-node:{node['id']}"
        units.append(dict(
            unitId=unit_id, parentUnitId=groups[group], kind="SUBJECT",
            title=node["name"], order=len(units), subjectKey=key, subjectKnowledgeId=node["id"],
        ))
        memberships.append(dict(
            knowledgeId=node["id"], name=node["name"], role="CORE", primaryUnitId=unit_id,
            reasonCodes=["DOCUMENT_NODE"], group=group, topic=node.get("topic") or "",
        ))
    return {"units": units, "memberships": memberships}


def teaching_layout(session, graph, document, snapshot=None):
    groups, curated = placement_policy()
    relation_ids = list(document.relation_ids or [])
    layout = deepcopy(snapshot.payload or {}) if snapshot else {}
    layout.setdefault("units", [])
    layout.setdefault("memberships", [])
    covered = {member["knowledgeId"] for member in layout["memberships"]}
    nodes, edges = _facts(graph, list(document.knowledge_ids or []), relation_ids)
    extra = _fallback_outline([node for node in nodes if node["id"] not in covered], groups)
    existing_groups = {unit["title"]: unit["unitId"] for unit in layout["units"] if unit["kind"] == "GROUP"}
    replacements = {unit["unitId"]: existing_groups[unit["title"]] for unit in extra["units"]
                    if unit["kind"] == "GROUP" and unit["title"] in existing_groups}
    for unit in extra["units"]:
        if unit["unitId"] not in replacements:
            parent = unit.get("parentUnitId")
            unit["parentUnitId"] = replacements.get(parent, parent)
            layout["units"].append(unit)
    layout["memberships"].extend(extra["memberships"])
    units = {unit["unitId"]: unit for unit in layout["units"]}
    subjects = {
        unit["subjectKnowledgeId"]: unit for unit in units.values()
        if unit["kind"] == "SUBJECT" and unit.get("subjectKnowledgeId")
    }
    by_key = {unit.get("subjectKey"): unit for unit in subjects.values()}
    placement_keys = curated.keys() | {parent for parent, _ in curated.values()}
    memberships = {member["knowledgeId"]: member for member in layout["memberships"]}
    for node in nodes:
        key = node["semanticKey"]
        member = memberships.get(node["id"])
        if key not in placement_keys or key in by_key or not member:
            continue
        if member["role"] != "DETAIL":
            continue
        unit = {
            "unitId": f"teaching-detail:{node['id']}", "parentUnitId": member["primaryUnitId"],
            "kind": "DETAIL", "title": node["name"], "order": len(units),
            "subjectKey": key, "detailKnowledgeId": node["id"],
        }
        units[unit["unitId"]] = unit
        by_key[key] = unit
        layout["units"].append(unit)
        member["primaryUnitId"] = unit["unitId"]
    for key, (parent_key, dimension) in curated.items():
        child, parent = by_key.get(key), by_key.get(parent_key)
        if child and parent:
            _set_parent(units, child["unitId"], parent["unitId"], dimension, "CURRICULUM")

    if edges:
        approved = session.scalars(select(KnowledgeCandidate).where(
            KnowledgeCandidate.document_id == document.id,
            KnowledgeCandidate.kind == "RELATION",
            KnowledgeCandidate.origin == "EXTRACT",
            KnowledgeCandidate.status == "APPROVED",
            KnowledgeCandidate.created_knowledge_id.in_([edge["id"] for edge in edges]),
        ))
        evidence = {item.created_knowledge_id: item.evidence or [] for item in approved}
        candidates = {}
        for edge in edges:
            child, parent = subjects.get(edge["child"]), subjects.get(edge["parent"])
            if not child or not parent or child.get("placementReason") == "CURRICULUM":
                continue
            if any(_source_says_part_of(item.get("quote", ""), child["title"], parent["title"])
                   for item in evidence.get(edge["id"], ())):
                candidates.setdefault(child["unitId"], set()).add(parent["unitId"])
        for child, parent_options in sorted(candidates.items()):
            if len(parent_options) == 1:
                _set_parent(units, child, next(iter(parent_options)), "mechanism", "SOURCE_PART_OF")

    for member in layout["memberships"]:
        unit = units.get(member["primaryUnitId"])
        while unit and unit.get("parentUnitId"):
            unit = units[unit["parentUnitId"]]
        if unit and unit["kind"] == "GROUP":
            member["group"] = unit["title"]
    return layout


def lesson_placement(layout, knowledge_id):
    units = {unit["unitId"]: unit for unit in layout["units"]}
    subject = next(
        (unit for unit in units.values()
         if (unit.get("subjectKnowledgeId") or unit.get("detailKnowledgeId")) == knowledge_id), None,
    )
    if not subject:
        return "", {}, set()
    parent = units.get(subject.get("parentUnitId"))
    by_dimension = {}
    excluded = set()
    ancestor = parent
    while ancestor:
        if ancestor.get("subjectKey"):
            excluded.add(ancestor["subjectKey"])
        ancestor = units.get(ancestor.get("parentUnitId"))
    for child in units.values():
        if child.get("parentUnitId") == subject["unitId"] and child.get("dimensionId"):
            by_dimension.setdefault(child["dimensionId"], []).append(child["title"])
        if child.get("subjectKey") and child is not subject:
            ancestor_id = child.get("parentUnitId")
            while ancestor_id:
                if ancestor_id == subject["unitId"]:
                    excluded.add(child["subjectKey"])
                    break
                ancestor_id = units[ancestor_id].get("parentUnitId")
    parent_title = parent["title"] if parent and parent["kind"] in {"SUBJECT", "DETAIL"} else ""
    return parent_title, by_dimension, excluded
