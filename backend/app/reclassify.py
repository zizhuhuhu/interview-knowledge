"""Reclassify one owned document without extracting or replacing any graph data.

Default is a preview. --apply saves a local snapshot before changing metadata.
"""

import argparse
import json
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import select

from app.config import PROJECT_DIR, get_settings
from app.db.mysql import MySQLDatabase
from app.db.neo4j import Neo4jDatabase
from app.graph import GraphRepository
from app.models import AuditLog, Document, KnowledgeCandidate, ParseTask, utcnow
from app.outline import chapter_contexts, classify_concepts


def reclassify(document_id: str, apply: bool = False):
    sql = MySQLDatabase(get_settings())
    neo = Neo4jDatabase(get_settings())
    graph = GraphRepository(neo)
    try:
        with sql.session_factory() as db:
            document = db.scalar(
                select(Document).where(Document.id == document_id).with_for_update()
            )
            if not document or document.deleted_at:
                raise ValueError("Document not found")
            if db.scalar(
                select(ParseTask.id).where(
                    ParseTask.document_id == document_id,
                    ParseTask.status.in_(["RUNNING", "QUEUED"]),
                )
            ):
                raise ValueError("Wait for document tasks to finish")
            doc_name = getattr(document, "original_name", "") or getattr(
                document, "name", ""
            )
            chapters, _ = chapter_contexts(document.segments, doc_name)
            if not chapters:
                raise ValueError("No reliable source chapter outline; no changes made")
            candidates = db.scalars(
                select(KnowledgeCandidate).where(
                    KnowledgeCandidate.document_id == document_id,
                    KnowledgeCandidate.kind == "CONCEPT",
                )
            ).all()
            rows = [
                {
                    **c.payload,
                    "name": c.name,
                    "evidence": c.evidence,
                    "candidateId": c.id,
                }
                for c in candidates
            ]
            classify_concepts(rows, document.segments, doc_name)
            nodes, _ = graph.list_nodes(
                "Knowledge", 1, 10000, ids=document.knowledge_ids
            )
            grouped = []
            shared = db.scalars(
                select(Document).where(
                    Document.id != document_id, Document.deleted_at.is_(None)
                )
            ).all()
            for node in nodes:
                if node.get("sourceId") != document.source_id or any(
                    node["id"] in other.knowledge_ids for other in shared
                ):
                    raise ValueError(
                        "Shared or externally owned knowledge needs document-specific classification"
                    )
                matches = [
                    c for c in candidates if c.created_knowledge_id == node["id"]
                ]
                if not matches:
                    raise ValueError("Missing concept evidence; no changes made")
                grouped.append(
                    {**node, "evidence": [e for c in matches for e in c.evidence]}
                )
            classify_concepts(grouped, document.segments, doc_name)
            if any(item["topic"] == "待归类" for item in grouped):
                raise ValueError(
                    "Some knowledge has no chapter evidence; review preview first"
                )
            report = {
                "documentId": document_id,
                "chapters": chapters,
                "knowledge": len(nodes),
                "relations": len(document.relation_ids),
                "before": dict(Counter(n.get("topic", "") for n in nodes)),
                "after": dict(Counter(n["topic"] for n in grouped)),
                "applied": apply,
            }
            if not apply:
                return report
            folder = PROJECT_DIR / "data" / "maintenance"
            folder.mkdir(parents=True, exist_ok=True)
            snapshot = folder / (
                "topics-"
                + document_id
                + "-"
                + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
                + ".json"
            )
            snapshot.write_text(
                json.dumps(
                    {
                        "report": report,
                        "nodes": nodes,
                        "candidates": [
                            {"id": c.id, "payload": c.payload} for c in candidates
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )
            old = {n["id"]: n.get("topic", "") for n in nodes}
            updates = [
                {
                    "id": n["id"],
                    "old": old[n["id"]],
                    "topic": n["topic"],
                    "sectionPath": n["sectionPath"],
                    "topicOrder": n["topicOrder"],
                }
                for n in grouped
            ]

            def write(tx):
                result = tx.run(
                    "UNWIND $rows AS row MATCH (n:Knowledge {id:row.id}) WHERE n.sourceId=$source AND coalesce(n.topic,'')=row.old SET n.topic=row.topic,n.sectionPath=row.sectionPath,n.topicOrder=row.topicOrder,n.updatedAt=$now RETURN count(n) AS total",
                    rows=updates,
                    source=document.source_id,
                    now=utcnow().isoformat(),
                ).single()
                if result["total"] != len(updates):
                    raise ValueError(
                        "Knowledge changed concurrently; graph transaction rolled back"
                    )
                graph.audit(
                    tx, document.uploaded_by, "knowledge.reclassify", document_id
                )

            graph.write(write)
            by_id = {r["candidateId"]: r for r in rows}
            for candidate in candidates:
                row = by_id[candidate.id]
                candidate.payload = {
                    **candidate.payload,
                    "originalTopic": candidate.payload.get(
                        "originalTopic", candidate.payload.get("topic", "")
                    ),
                    **{k: row[k] for k in ("topic", "sectionPath", "topicOrder")},
                }
            db.add(
                AuditLog(
                    actor_id=document.uploaded_by,
                    action="document.reclassify",
                    resource_id=document_id,
                )
            )
            document.updated_at = utcnow()
            db.commit()
            report["snapshot"] = str(snapshot)
            return report
    finally:
        sql.close()
        neo.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("document_id")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            reclassify(args.document_id, args.apply), ensure_ascii=False, indent=2
        )
    )
