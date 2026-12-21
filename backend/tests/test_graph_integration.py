import os
from uuid import uuid4

import pytest
from conftest import login

from app.config import get_settings
from app.db.neo4j import Neo4jDatabase
from app.graph import GraphRepository


@pytest.mark.skipif(
    os.environ.get("RUN_GRAPH_TESTS") != "1", reason="requires project Neo4j"
)
def test_real_graph_crud_validation_and_parameterization(api):
    client, _, _ = api
    graph = Neo4jDatabase(get_settings())
    prefix = "test_" + uuid4().hex
    ids = []
    client.app.state.graph = GraphRepository(graph)
    headers = login(client)
    try:
        source = client.post(
            "/api/v1/admin/sources",
            json={"title": prefix, "url": "https://docs.example.com/reference"},
            headers=headers,
        )
        assert source.status_code == 201, source.text
        source_id = source.json()["id"]
        ids.append(source_id)
        invalid = client.post(
            "/api/v1/admin/sources",
            json={"title": "bad URL", "url": "javascript:alert(1)"},
            headers=headers,
        )
        assert invalid.status_code == 422
        nodes = []
        for index in range(2):
            payload = {
                "name": f"{prefix}_{index}",
                "semanticKey": f"{prefix}:{index}",
                "summary": "integration test",
                "sourceId": source_id,
                "status": "PUBLISHED",
            }
            response = client.post(
                "/api/v1/admin/knowledge", json=payload, headers=headers
            )
            assert response.status_code == 201, response.text
            node = response.json()
            nodes.append(node)
            ids.append(node["id"])
            duplicate = client.post(
                "/api/v1/admin/knowledge", json=payload, headers=headers
            )
            assert duplicate.status_code == 409
        query = client.get(
            "/api/v1/admin/knowledge", params={"q": prefix, "pageSize": 1}
        )
        assert (
            query.status_code == 200
            and query.json()["total"] == 2
            and len(query.json()["items"]) == 1
        )
        assert (
            client.get(
                "/api/v1/admin/knowledge", params={"q": "') DETACH DELETE n //"}
            ).json()["total"]
            == 0
        )
        first = {
            key: value
            for key, value in nodes[0].items()
            if key not in {"id", "updatedAt", "sourceHighlights", "documentPaths"}
        }
        first["summary"] = "updated definition"
        updated = client.put(
            f"/api/v1/admin/knowledge/{nodes[0]['id']}", json=first, headers=headers
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["summary"] == "updated definition"
        edge = {
            "from": nodes[0]["id"],
            "to": nodes[1]["id"],
            "type": "USES",
            "explanation": "test relation",
            "sourceId": source_id,
        }
        self_edge = dict(edge, to=edge["from"])
        assert (
            client.post(
                "/api/v1/admin/relations", json=self_edge, headers=headers
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/admin/relations",
                json=dict(edge, to=str(uuid4())),
                headers=headers,
            ).status_code
            == 422
        )
        response = client.post("/api/v1/admin/relations", json=edge, headers=headers)
        assert response.status_code == 201, response.text
        relation_id = response.json()["id"]
        ids.append(relation_id)
        assert (
            client.get(f"/api/v1/admin/relations/{relation_id}").json()["from"]
            == edge["from"]
        )
        assert (
            client.post(
                "/api/v1/admin/relations", json=edge, headers=headers
            ).status_code
            == 409
        )
        assert (
            client.delete(
                f"/api/v1/admin/knowledge/{nodes[0]['id']}", headers=headers
            ).status_code
            == 409
        )
        assert (
            client.delete(
                f"/api/v1/admin/sources/{source_id}", headers=headers
            ).status_code
            == 409
        )
        assert (
            client.delete(
                f"/api/v1/admin/relations/{relation_id}", headers=headers
            ).status_code
            == 204
        )
        for node in nodes:
            assert (
                client.delete(
                    f"/api/v1/admin/knowledge/{node['id']}", headers=headers
                ).status_code
                == 204
            )
        assert (
            client.delete(
                f"/api/v1/admin/sources/{source_id}", headers=headers
            ).status_code
            == 204
        )
    finally:
        with graph.driver.session(database=graph.database) as session:
            # Only this run's UUIDs/prefix are eligible for cleanup.
            candidates = list(
                session.run(
                    "MATCH (n) WHERE (n:Knowledge AND n.semanticKey STARTS WITH $prefix) OR (n:Source AND n.title=$prefix) RETURN n.id AS id",
                    prefix=prefix,
                )
            )
            ids.extend(row["id"] for row in candidates)
            session.run(
                "MATCH (n) WHERE (n:Knowledge OR n:Source) AND n.id IN $ids DETACH DELETE n",
                ids=ids,
            ).consume()
            session.run(
                "MATCH (e:AdminEvent) WHERE e.resourceId IN $ids DELETE e", ids=ids
            ).consume()
        graph.close()
