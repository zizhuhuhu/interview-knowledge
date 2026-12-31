from types import SimpleNamespace

from app.knowledge_structure import knowledge_paths, redis_path, structure_path
from app.models import Document, KnowledgeCandidate
from app.schemas import KnowledgeInput
from conftest import login
from sqlalchemy import event


def test_structure_join_does_not_repeat_document_body_and_loads_it_once(api):
    _, database, _ = api
    with database.session_factory() as db:
        db.add(
            Document(
                id="perf-doc",
                name="redis.md",
                original_name="redis.md",
                object_key="perf.md",
                scope="Redis",
                source_id="source",
                byte_size=100,
                sha256="0" * 64,
                uploaded_by="test-admin",
                knowledge_ids=["a", "b"],
                segments=[
                    {
                        "index": 1,
                        "text": "## 基础\nGEO 和 Geohash 用于地理空间。",
                        "locator": "第1行",
                    }
                ],
            )
        )
        for identifier, name in [("a", "GEO"), ("b", "Geohash")]:
            db.add(
                KnowledgeCandidate(
                    id=identifier,
                    document_id="perf-doc",
                    kind="CONCEPT",
                    name=name,
                    status="APPROVED",
                    created_knowledge_id=identifier,
                    evidence=[
                        {"segmentIndex": 1, "quote": "GEO 和 Geohash 用于地理空间。"}
                    ],
                )
            )
        db.commit()
    with database.session_factory() as db:
        statements = []

        def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
            statements.append(statement)

        engine = db.get_bind()
        event.listen(engine, "before_cursor_execute", capture)
        try:
            result = knowledge_paths(
                db,
                [
                    {"id": "a", "name": "GEO", "sourceId": "source"},
                    {"id": "b", "name": "Geohash", "sourceId": "source"},
                ],
                "perf-doc",
            )
        finally:
            event.remove(engine, "before_cursor_execute", capture)
        joined = [s for s in statements if "JOIN documents" in s]
        assert joined and all("documents.segments" not in s for s in joined)
        body_reads = [s for s in statements if "SELECT documents.segments" in s]
        assert len(body_reads) == 1
        assert all(
            p[0]["path"] == ["数据类型与命令", "地理空间"] for p in result.values()
        )


def test_redis_concepts_are_grouped_by_learning_modules_not_broad_source_chapter():
    expected = {
        "GEO": ["数据类型与命令", "地理空间"],
        "Geohash": ["数据类型与命令", "地理空间"],
        "字符串": ["数据类型与命令", "基础数据类型"],
        "Bitmap": ["数据类型与命令", "统计类型"],
        "Guava Cache": ["缓存设计", "缓存工具与多级缓存"],
        "持久化": ["持久化", "持久化概览"],
        "内存淘汰策略": ["内存与运维", "内存淘汰"],
        "RDB": ["持久化", "RDB 快照"],
        "listpack": ["执行模型与底层结构", "紧凑编码"],
        "延迟双删": ["缓存设计", "一致性与更新"],
    }
    for name, path in expected.items():
        assert redis_path(name, "基础 / 1.说说什么是 Redis?", "基础") == path
    assert redis_path("epoll", "基础 / 能详细说一下IO多路复用吗？", "基础") == [
        "执行模型与底层结构",
        "IO 多路复用",
    ]
    assert redis_path("XX", "基础 / 常用命令 / 详细说说 set 命令？", "基础") == [
        "数据类型与命令",
        "常用命令",
    ]


def test_shared_java_set_is_a_reference_and_is_not_relabelled_as_redis_set():
    doc = SimpleNamespace(
        id="redis",
        name="redis.md",
        original_name="redis.md",
        scope="Redis",
        source_id="redis-source",
    )
    node = {"name": "Set", "scope": "Java 集合", "sourceId": "java-source"}
    path = structure_path(
        node, doc, {"topic": "基础", "sectionPath": "基础 / 数据类型"}
    )
    assert path["reference"] and path["path"] == ["关联基础", "Java 集合"]
    assert node["scope"] == "Java 集合"


def test_non_markdown_document_falls_back_to_node_topic_instead_of_unclassified():
    doc = SimpleNamespace(
        id="docker-pdf",
        name="docker.pdf",
        original_name="docker.pdf",
        scope="docker",
        source_id="docker-source",
    )
    node = {"name": "Docker 容器", "topic": "核心原理与架构", "sourceId": "docker-source"}
    path = structure_path(node, doc, {"topic": "", "sectionPath": ""})
    assert path["path"] == ["核心原理与架构"]


def test_api_paths_are_document_scoped_read_only_and_preserve_shared_identity(api):
    client, database, _ = api
    row = {
        **KnowledgeInput(
            name="Guava Cache",
            semantic_key="cache:guava",
            summary="原有说明",
            source_id="source",
        ).model_dump(by_alias=True),
        "id": "guava",
        "updatedAt": "2026-12-05",
    }

    class Graph:
        def list_nodes(self, *args, **kwargs):
            return [row], 1

        def get(self, *args):
            return row

    client.app.state.graph = Graph()
    with database.session_factory() as db:
        db.add(
            Document(
                id="redis",
                name="redis.md",
                original_name="redis.md",
                object_key="redis.md",
                scope="Redis",
                source_id="source",
                byte_size=10,
                sha256="0" * 64,
                uploaded_by="test-admin",
                knowledge_ids=["guava"],
                segments=[
                    {
                        "index": 1,
                        "text": "## 基础\n### 1.说说 Redis\nGuava Cache 是本地缓存。",
                        "locator": "第 1 行",
                    }
                ],
            )
        )
        db.add(
            KnowledgeCandidate(
                id="concept",
                document_id="redis",
                kind="CONCEPT",
                name="Guava Cache",
                status="APPROVED",
                created_knowledge_id="guava",
                evidence=[{"segmentIndex": 1, "quote": "Guava Cache 是本地缓存。"}],
            )
        )
        db.commit()
        assert knowledge_paths(db, [row])["guava"][0]["path"] == [
            "缓存设计",
            "缓存工具与多级缓存",
        ]
    path = "/api/v1/admin/knowledge"
    assert client.get(path).status_code == 401
    login(client)
    response = client.get(path, params={"documentId": "redis"})
    item = response.json()["items"][0]
    assert item["id"] == "guava" and item["summary"] == "原有说明"
    assert item["documentPaths"][0]["documentId"] == "redis"
    assert item["documentPaths"][0]["path"] == ["缓存设计", "缓存工具与多级缓存"]
    payload = {
        k: v
        for k, v in item.items()
        if k not in {"id", "updatedAt", "sourceHighlights"}
    }
    assert client.put(path + "/guava", json=payload).status_code == 422
