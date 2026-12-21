"""Read-only diagnostics snapshot for the six-dimension learning layer (P0).

The snapshot deliberately contains identifiers, counts and coverage facts only.
It never stores segment text, quotes, credentials or model output, so it can be
committed as a migration baseline.
"""

from __future__ import annotations

import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text

from app.config import get_settings
from app.db.mysql import MySQLDatabase
from app.db.neo4j import Neo4jDatabase
from app.models import Document, KnowledgeCandidate, ParseTask

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
DEFAULT_OUTPUT = PROJECT_DIR / "outputs" / "learning-migration" / "baseline.json"

ARRAYLIST_KEY = "java:java.util.arraylist"
LINKEDLIST_KEY = "java:java.util.linkedlist"


def _mysql_section(database: MySQLDatabase) -> dict[str, Any]:
    with database.session_factory() as session:
        revision = session.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        documents = session.scalars(select(Document).order_by(Document.created_at)).all()
        candidate_states = session.execute(
            select(KnowledgeCandidate.status, KnowledgeCandidate.origin, func.count())
            .group_by(KnowledgeCandidate.status, KnowledgeCandidate.origin)
        ).all()
        task_states = session.execute(
            select(ParseTask.kind, ParseTask.status, func.count()).group_by(
                ParseTask.kind, ParseTask.status
            )
        ).all()
        return {
            "alembicRevision": revision,
            "documents": [
                {
                    "id": document.id,
                    "name": document.name,
                    "scope": document.scope,
                    "status": document.status,
                    "segments": document.segment_count,
                    "knowledgeIds": len(document.knowledge_ids or []),
                    "relationIds": len(document.relation_ids or []),
                    "extractionStatus": document.extraction_status,
                    "deleted": document.deleted_at is not None,
                    "sha256": (document.sha256 or "")[:12],
                }
                for document in documents
            ],
            "candidates": [
                {"status": status, "origin": origin, "count": count}
                for status, origin, count in candidate_states
            ],
            "parseTasks": [
                {"kind": kind, "status": status, "count": count}
                for kind, status, count in task_states
            ],
        }


def _neo4j_section(graph: Neo4jDatabase) -> dict[str, Any]:
    def run(cypher: str, **params: Any) -> list[dict[str, Any]]:
        with graph.driver.session(database=graph.database) as session:
            return [dict(record) for record in session.run(cypher, **params)]

    totals = run(
        """
        MATCH (n:Knowledge) WITH count(n) AS knowledge
        CALL () { MATCH ()-[r]->() WHERE type(r) <> 'ADMIN_EVENT' RETURN count(r) AS relations }
        CALL () { MATCH (s:Source) RETURN count(s) AS sources }
        RETURN knowledge, relations, sources
        """
    )
    scopes = run(
        "MATCH (n:Knowledge) RETURN coalesce(n.scope,'') AS scope, count(*) AS total "
        "ORDER BY total DESC, scope"
    )
    relation_types = run(
        "MATCH (:Knowledge)-[r]->(:Knowledge) RETURN type(r) AS type, count(*) AS total "
        "ORDER BY total DESC, type"
    )
    arraylist = run(
        """
        MATCH (n:Knowledge {semanticKey:$key})
        OPTIONAL MATCH (n)-[r]->(other:Knowledge)
        RETURN n.id AS id, n.name AS name, n.topic AS topic,
               collect({type: type(r), name: other.name, key: other.semanticKey}) AS relations
        """,
        key=ARRAYLIST_KEY,
    )
    linkedlist = run(
        "MATCH (n:Knowledge {semanticKey:$key}) RETURN n.id AS id, n.name AS name",
        key=LINKEDLIST_KEY,
    )
    duplicate_keys = run(
        "MATCH (n:Knowledge) WITH n.semanticKey AS key, count(*) AS total "
        "WHERE total > 1 RETURN key, total ORDER BY total DESC, key LIMIT 20"
    )
    return {
        "totals": totals[0] if totals else {},
        "scopes": scopes,
        "relationTypes": relation_types,
        "arraylist": arraylist[0] if arraylist else None,
        "linkedlistPresent": bool(linkedlist),
        "duplicateSemanticKeys": duplicate_keys,
    }


def collect() -> dict[str, Any]:
    settings = get_settings()
    database = MySQLDatabase(settings)
    graph = Neo4jDatabase(settings)
    try:
        return {
            "generatedAt": datetime.now(UTC).isoformat(),
            "python": platform.python_version(),
            "executable": sys.version.split()[0],
            "mysql": _mysql_section(database),
            "neo4j": _neo4j_section(graph),
        }
    finally:
        database.close()
        graph.close()


def write(output: Path = DEFAULT_OUTPUT) -> Path:
    payload = collect()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    return output
