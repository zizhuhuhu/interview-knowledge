"""Project independently learnable concepts, not every sentence, as graph links."""

from app.learning_policy import normalize_key
from app.learning_schemas import RelatedConcept
from app.teaching_hierarchy import teaching_layout

MAX_LINKS = 4


def attach_links(summary, session, graph, document, outline):
    """Read-time projection also repairs visibility for existing article versions.

    Links are document-scoped teaching navigation, never invented fact edges.
    Only SUBJECT children qualify; DETAIL steps/parameters remain in prose.
    """
    layout = teaching_layout(session, graph, document, outline)
    subjects = [
        u
        for u in layout["units"]
        if u.get("kind") == "SUBJECT" and u.get("subjectKnowledgeId")
    ]
    by_key = {normalize_key(u.get("subjectKey", "")): u for u in subjects}
    center = next(
        (u for u in subjects if u["subjectKnowledgeId"] == summary.knowledgeId), None
    )
    allowed_ids = set(document.knowledge_ids or []) - {summary.knowledgeId}
    dimensions = []
    for dimension in summary.dimensions:
        links = []
        seen = set()
        children = [
            RelatedConcept(
                semanticKey=u["subjectKey"],
                name=u["title"],
                knowledgeId=u["subjectKnowledgeId"],
            )
            for u in subjects
            if center
            and u.get("parentUnitId") == center["unitId"]
            and u.get("dimensionId") == dimension.id
        ]
        for link in [*children, *dimension.relatedConcepts]:
            node = by_key.get(normalize_key(link.semanticKey))
            if not node:
                continue
            kid = node["subjectKnowledgeId"] if node else link.knowledgeId
            # An LLM cannot invent a traversable ID or leak another document's nodes.
            if kid not in allowed_ids or kid in seen:
                continue
            seen.add(kid)
            links.append(
                RelatedConcept(
                    semanticKey=link.semanticKey,
                    name=node["title"] if node else link.name,
                    knowledgeId=kid,
                )
            )
        dimensions.append(
            dimension.model_copy(update={"relatedConcepts": links[:MAX_LINKS]})
        )
    from app.learning_granularity import brief_unit

    unit = next(
        (
            u
            for u in layout["units"]
            if (u.get("subjectKnowledgeId") or u.get("detailKnowledgeId"))
            == summary.knowledgeId
        ),
        None,
    )
    return summary.model_copy(
        update={
            "dimensions": dimensions,
            "readingMode": "BRIEF" if brief_unit(unit, layout["units"]) else "TOPIC",
        }
    )
