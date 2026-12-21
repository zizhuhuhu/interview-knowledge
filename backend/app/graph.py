from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.errors import AppError
from app.schemas import KnowledgeInput, RelationInput, SourceInput

TYPES = ("IS_A", "PART_OF", "USES", "REQUIRES", "CONTRASTS_WITH")


class GraphRepository:
    """Each command and its graph audit entry commit in one Neo4j transaction."""

    def __init__(self, database):
        self.database = database

    def read(self, operation, *args):
        with self.database.driver.session(database=self.database.database) as session:
            return session.execute_read(operation, *args)

    def write(self, operation, *args):
        with self.database.driver.session(database=self.database.database) as session:
            return session.execute_write(operation, *args)

    def initialize(self):
        with self.database.driver.session(database=self.database.database) as session:
            for label in ("Knowledge", "Source"):
                session.run(
                    f"CREATE CONSTRAINT admin_{label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE"
                ).consume()
            session.run(
                "CREATE CONSTRAINT admin_knowledge_key IF NOT EXISTS FOR (n:Knowledge) REQUIRE n.semanticKey IS UNIQUE"
            ).consume()
            for kind in TYPES:
                session.run(
                    f"CREATE CONSTRAINT admin_relation_{kind.lower()} IF NOT EXISTS FOR ()-[r:{kind}]-() REQUIRE r.id IS UNIQUE"
                ).consume()

    @staticmethod
    def audit(tx, actor: str, action: str, resource_id: str):
        tx.run(
            "CREATE (:AdminEvent {id:$id, actorId:$actor, action:$action, resourceId:$resource, createdAt:$now})",
            id=str(uuid4()),
            actor=actor,
            action=action,
            resource=resource_id,
            now=datetime.now(timezone.utc).isoformat(),
        ).consume()

    @staticmethod
    def _exists(tx, label: str, resource_id: str):
        return tx.run(f"MATCH (n:{label} {{id:$id}}) RETURN n", id=resource_id).single()

    @staticmethod
    def _lock_node(tx, label: str, resource_id: str):
        return tx.run(
            f"MATCH (n:{label} {{id:$id}}) SET n._version=coalesce(n._version,0)+1 RETURN n",
            id=resource_id,
        ).single()

    def match_knowledge(self, names: list[str]) -> dict[str, str]:
        """Map a lower-cased concept name to an existing Knowledge id."""
        wanted = sorted(
            {name.strip().lower() for name in names if name and name.strip()}
        )
        if not wanted:
            return {}

        def operation(tx):
            rows = tx.run(
                "MATCH (n:Knowledge) "
                "WHERE toLower(n.name) IN $names "
                "OR toLower(coalesce(n.semanticKey,'')) IN $names "
                "OR any(alias IN split(coalesce(n.aliases,''), ',') "
                "WHERE toLower(trim(alias)) IN $names) "
                "RETURN n.id AS id, toLower(n.name) AS name, "
                "toLower(coalesce(n.semanticKey,'')) AS key, "
                "split(coalesce(n.aliases,''), ',') AS aliases",
                names=wanted,
            ).data()
            found: dict[str, str] = {}
            for row in rows:
                keys = [row["name"], row["key"]]
                keys += [alias.strip().lower() for alias in row["aliases"]]
                for key in keys:
                    if key in wanted:
                        found.setdefault(key, row["id"])
            return found

        return self.read(operation)

    def add_alias(self, resource_id: str, alias: str, actor: str) -> None:
        """Remember an alternative name so relations written with it still resolve."""

        def operation(tx):
            tx.run(
                "MATCH (n:Knowledge {id:$id}) "
                "SET n.aliases = CASE "
                "  WHEN coalesce(n.aliases,'') = '' THEN $alias "
                "  WHEN n.aliases CONTAINS $alias THEN n.aliases "
                "  ELSE n.aliases + ',' + $alias END",
                id=resource_id,
                alias=alias,
            ).consume()
            self.audit(tx, actor, "knowledge.alias", resource_id)

        self.write(operation)

    def find_source_by_locator(self, locator: str) -> str | None:
        """Reuse the Source already created for a document instead of duplicating."""

        def operation(tx):
            row = tx.run(
                "MATCH (s:Source) WHERE s.locator = $locator RETURN s.id LIMIT 1",
                locator=locator,
            ).single()
            return row["id"] if row else None

        return self.read(operation)

    def get(self, label: str, resource_id: str) -> dict:
        assert label in {"Knowledge", "Source"}

        def operation(tx):
            row = self._exists(tx, label, resource_id)
            if row is None:
                raise AppError(404, "NOT_FOUND", "未找到该记录")
            return dict(row["n"])

        return self.read(operation)

    def list_nodes(
        self,
        label: str,
        page: int,
        page_size: int,
        q="",
        status="",
        scope="",
        ids: list | None = None,
        missing=False,
    ):
        assert label in {"Knowledge", "Source"}
        clauses, params = (
            [],
            {"q": q.lower(), "offset": (page - 1) * page_size, "limit": page_size},
        )
        if q:
            clauses.append(
                "(toLower(coalesce(n.name,n.title,'')) CONTAINS $q OR toLower(coalesce(n.aliases,n.publisher,'')) CONTAINS $q OR toLower(coalesce(n.semanticKey,'')) CONTAINS $q)"
            )
        for key, value in (("status", status), ("scope", scope)):
            if value:
                clauses.append(f"n.{key} = ${key}")
                params[key] = value
        if ids is not None:
            clauses.append("n.id IN $ids")
            params["ids"] = ids
        if missing:
            clauses.append("coalesce(n.sourceId,'') = ''")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""

        def operation(tx):
            total = tx.run(
                f"MATCH (n:{label}){where} RETURN count(n) AS total", **params
            ).single()["total"]
            rows = tx.run(
                f"MATCH (n:{label}){where} RETURN properties(n) AS data ORDER BY coalesce(n.updatedAt,n.createdAt,'') DESC,n.id SKIP $offset LIMIT $limit",
                **params,
            )
            return [dict(row["data"]) for row in rows], total

        return self.read(operation)

    def save_source(
        self, resource_id: str, payload: SourceInput, actor: str, create: bool
    ):
        data = payload.model_dump(by_alias=True)
        data.update(
            id=resource_id,
            status="AVAILABLE" if (payload.url or payload.locator) else "MISSING",
            updatedAt=datetime.now(timezone.utc).isoformat(),
        )

        def operation(tx):
            if not create and not self._lock_node(tx, "Source", resource_id):
                raise AppError(404, "NOT_FOUND", "未找到资料来源")
            tx.run(
                "MERGE (n:Source {id:$id}) SET n += $data", id=resource_id, data=data
            ).consume()
            self.audit(tx, actor, "source.save", resource_id)
            return data

        return self.write(operation)

    def save_knowledge(
        self, resource_id: str, payload: KnowledgeInput, actor: str, create: bool
    ):
        data = payload.model_dump(by_alias=True)
        data.update(id=resource_id, updatedAt=datetime.now(timezone.utc).isoformat())

        def operation(tx):
            if not create and not self._lock_node(tx, "Knowledge", resource_id):
                raise AppError(404, "NOT_FOUND", "未找到知识点")
            if payload.source_id and not self._lock_node(
                tx, "Source", payload.source_id
            ):
                raise AppError(422, "SOURCE_NOT_FOUND", "关联的资料来源不存在")
            if payload.status == "PUBLISHED" and not payload.source_id:
                raise AppError(422, "SOURCE_REQUIRED", "入库知识需要关联来源")
            tx.run(
                "MERGE (n:Knowledge {id:$id}) SET n += $data", id=resource_id, data=data
            ).consume()
            self.audit(tx, actor, "knowledge.save", resource_id)
            return data

        return self.write(operation)

    def list_relations(self, page: int, page_size: int, q="", kind=""):
        def operation(tx):
            params = {
                "types": list(TYPES),
                "q": q.lower(),
                "kind": kind,
                "offset": (page - 1) * page_size,
                "limit": page_size,
            }
            match = "MATCH (a:Knowledge)-[r]->(b:Knowledge) WHERE type(r) IN $types AND ($kind='' OR type(r)=$kind) AND ($q='' OR toLower(a.name) CONTAINS $q OR toLower(b.name) CONTAINS $q)"
            total = tx.run(match + " RETURN count(r) AS total", **params).single()[
                "total"
            ]
            rows = tx.run(
                match
                + " RETURN properties(r) AS data,a.id AS start,b.id AS end,type(r) AS kind ORDER BY r.id SKIP $offset LIMIT $limit",
                **params,
            )
            return [
                dict(
                    row["data"],
                    **{"from": row["start"], "to": row["end"], "type": row["kind"]},
                )
                for row in rows
            ], total

        return self.read(operation)

    def find_relation_id(self, start_id: str, end_id: str, kind: str) -> str | None:
        """Return the id of an existing edge, treating CONTRASTS_WITH as symmetric."""
        if kind not in TYPES or not start_id or not end_id:
            return None
        start, end = (
            sorted([start_id, end_id])
            if kind == "CONTRASTS_WITH"
            else (start_id, end_id)
        )

        def operation(tx):
            row = tx.run(
                f"MATCH (a:Knowledge {{id:$start}})-[r:{kind}]->(b:Knowledge {{id:$end}}) RETURN r.id AS id LIMIT 1",
                start=start,
                end=end,
            ).single()
            return row["id"] if row else None

        return self.read(operation)

    def save_relation(
        self, resource_id: str, payload: RelationInput, actor: str, create: bool
    ):
        if payload.from_id == payload.to:
            raise AppError(422, "SELF_RELATION", "关系起点和终点不能相同")
        kind = payload.type
        assert kind in TYPES
        start, end = (
            sorted([payload.from_id, payload.to])
            if kind == "CONTRASTS_WITH"
            else (payload.from_id, payload.to)
        )
        data = payload.model_dump(by_alias=True, exclude={"from_id", "to", "type"})
        data["id"] = resource_id

        def operation(tx):
            # Serialize updates sharing endpoints, including duplicate checking.
            locked = list(
                tx.run(
                    "MATCH (n:Knowledge) WHERE n.id IN $ids WITH n ORDER BY n.id SET n._version=coalesce(n._version,0)+1 RETURN n.id AS id",
                    ids=[start, end],
                )
            )
            if len(locked) != 2:
                raise AppError(422, "ENDPOINT_NOT_FOUND", "关系端点不存在")
            if not self._lock_node(tx, "Source", payload.source_id):
                raise AppError(422, "SOURCE_NOT_FOUND", "资料来源不存在")
            existing = tx.run(
                "MATCH (:Knowledge)-[r]->(:Knowledge) WHERE type(r) IN $types AND r.id=$id RETURN r.id",
                id=resource_id,
                types=list(TYPES),
            ).single()
            if not create and not existing:
                raise AppError(404, "NOT_FOUND", "未找到知识关系")
            duplicate = tx.run(
                f"MATCH (a:Knowledge {{id:$start}})-[r:{kind}]->(b:Knowledge {{id:$end}}) WHERE r.id<>$id RETURN r.id",
                start=start,
                end=end,
                id=resource_id,
            ).single()
            if duplicate:
                raise AppError(409, "DUPLICATE_RELATION", "相同知识关系已存在")
            tx.run(
                "MATCH (:Knowledge)-[r]->(:Knowledge) WHERE type(r) IN $types AND r.id=$id DELETE r",
                id=resource_id,
                types=list(TYPES),
            ).consume()
            tx.run(
                f"MATCH (a:Knowledge {{id:$start}}),(b:Knowledge {{id:$end}}) CREATE (a)-[r:{kind}]->(b) SET r=$data",
                start=start,
                end=end,
                data=data,
            ).consume()
            self.audit(tx, actor, "relation.save", resource_id)
            return dict(data, **{"from": start, "to": end, "type": kind})

        return self.write(operation)

    def get_relation(self, resource_id: str):
        def operation(tx):
            row = tx.run(
                "MATCH (a:Knowledge)-[r]->(b:Knowledge) WHERE type(r) IN $types AND r.id=$id RETURN properties(r) AS data,a.id AS start,b.id AS end,type(r) AS kind",
                types=list(TYPES),
                id=resource_id,
            ).single()
            if row is None:
                raise AppError(404, "NOT_FOUND", "知识关系不存在")
            return dict(
                row["data"],
                **{"from": row["start"], "to": row["end"], "type": row["kind"]},
            )

        return self.read(operation)

    def delete(self, label: str, resource_id: str, actor: str):
        def operation(tx):
            if label == "Relation":
                row = tx.run(
                    "MATCH (:Knowledge)-[r]->(:Knowledge) WHERE type(r) IN $types AND r.id=$id WITH collect(r) AS rs FOREACH (r IN rs | DELETE r) RETURN size(rs) AS count",
                    id=resource_id,
                    types=list(TYPES),
                ).single()
                if not row["count"]:
                    raise AppError(404, "NOT_FOUND", "未找到知识关系")
            else:
                assert label in {"Knowledge", "Source"}
                if not self._lock_node(tx, label, resource_id):
                    raise AppError(404, "NOT_FOUND", "未找到该记录")
                if label == "Knowledge":
                    used = tx.run(
                        "MATCH (n:Knowledge {id:$id})-[r]-() RETURN count(r) AS count",
                        id=resource_id,
                    ).single()["count"]
                else:
                    used = tx.run(
                        "MATCH (n:Knowledge) WHERE n.sourceId=$id RETURN count(n) AS count",
                        id=resource_id,
                    ).single()["count"]
                    used += tx.run(
                        "MATCH ()-[r]->() WHERE type(r) IN $types AND r.sourceId=$id RETURN count(r) AS count",
                        id=resource_id,
                        types=list(TYPES),
                    ).single()["count"]
                if used:
                    raise AppError(409, "RESOURCE_IN_USE", "请先解除关联，再删除此记录")
                tx.run(
                    f"MATCH (n:{label} {{id:$id}}) DELETE n", id=resource_id
                ).consume()
            self.audit(tx, actor, f"{label.lower()}.delete", resource_id)

        self.write(operation)


def public_data(data: dict, model) -> Any:
    fields = {field.alias or name for name, field in model.model_fields.items()}
    return model.model_validate(
        {key: value for key, value in data.items() if key in fields}
    )
