"""End-to-end pipeline: upload, extract text, and automatically ingest model output."""

import re

from conftest import login
from pydantic import SecretStr
from test_candidates import FakeGraph

from app.expansion import ExpansionResult
from app.models import Document
from app.worker import TextWorker

MARKDOWN = """## 并发

AQS 是同步器基础，Condition 依赖 AQS 实现队列等待。
"""

MODEL_REPLY = {
    "concepts": [
        {
            "name": "AQS",
            "aliases": "AbstractQueuedSynchronizer",
            "semanticKey": "java:aqs",
            "summary": "同步器框架基础",
            "topic": "并发",
            "quote": "AQS 是同步器基础",
            "segment": 1,
        },
        {
            "name": "Condition",
            "aliases": "",
            "semanticKey": "java:condition",
            "summary": "基于 AQS 的等待队列",
            "topic": "并发",
            "quote": "Condition 依赖 AQS 实现队列等待",
            "segment": 1,
        },
    ],
    "relations": [
        {
            "from": "Condition",
            "to": "AQS",
            "type": "USES",
            "explanation": "Condition 基于 AQS 实现等待队列",
            "quote": "Condition 依赖 AQS 实现队列等待",
            "segment": 1,
        }
    ],
}


class FakeModel:
    def __init__(self, settings):
        self.settings = settings

    def complete_json(self, system, user):
        assert "正文片段" in user and "AQS" in user
        return MODEL_REPLY


SEGMENT_LINE = re.compile(r"【片段 \d+｜[^】]*】\n(.+)")


class ChunkModel:
    """Answers with one concept per request, quoted from the chunk it received."""

    calls = 0

    def __init__(self, settings):
        self.settings = settings

    def complete_json(self, system, user):
        type(self).calls += 1
        texts = SEGMENT_LINE.findall(user)
        assert texts, "prompt must carry numbered segments"
        name = re.search(r"Term\d+", texts[0])
        assert name, texts[0]
        return {
            "concepts": [
                {
                    "name": name.group(0),
                    "summary": f"{name.group(0)} 的定义",
                    "quote": texts[0],
                    "segment": 1,
                }
            ],
            "relations": [],
        }


def test_upload_extract_and_auto_ingest(api, monkeypatch):
    client, db, settings = api
    headers = login(client)
    settings.llm_base_url = "http://model.test/v1"
    settings.llm_api_key = SecretStr("stub")
    settings.llm_model = "stub"
    monkeypatch.setattr("app.worker.ChatModel", FakeModel)
    monkeypatch.setattr(
        "app.worker.expand",
        lambda *args, **kwargs: ExpansionResult(
            relations=[
                {
                    "from": "Condition",
                    "to": "AQS",
                    "type": "REQUIRES",
                    "explanation": "Condition 依赖 AQS",
                    "evidence": [],
                    "level": 1,
                }
            ],
            levels=1,
        ),
    )
    graph = FakeGraph()
    client.app.state.graph = graph

    uploaded = client.post(
        "/api/v1/admin/documents",
        files={"file": ("concurrency.md", MARKDOWN.encode())},
        data={"name": "并发基础", "scope": "Java"},
        headers=headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()["id"]

    worker = TextWorker(db, settings, graph)
    assert worker.process_once()  # TEXT
    assert worker.process_once()  # EXTRACT queued by the previous step

    with db.session_factory() as session:
        document = session.get(Document, document_id)
        assert document.status == "TEXT_READY"
        assert document.extraction_status == "READY"
        assert len(document.segments) == 2  # heading block + paragraph

    pending = client.get(
        f"/api/v1/admin/documents/{document_id}/candidates",
        params={"status": "PENDING"},
        headers=headers,
    ).json()
    assert pending["total"] == 0

    ingested = client.get(
        f"/api/v1/admin/documents/{document_id}/candidates",
        params={"status": "APPROVED"},
        headers=headers,
    ).json()
    assert ingested["total"] == 4
    assert {item["name"] for item in ingested["items"] if item["kind"] == "CONCEPT"} == {
        "AQS",
        "Condition",
    }
    assert any(item["origin"] == "EXPAND" for item in ingested["items"])
    assert len(graph.knowledge) == 2 and len(graph.relations) == 2

    detail = client.get(
        f"/api/v1/admin/documents/{document_id}", headers=headers
    ).json()
    assert detail["extractionStatus"] == "READY"
    assert detail["segments"] == 2
    assert len(detail["knowledgeIds"]) == 2 and len(detail["relationIds"]) == 2


def test_large_document_is_extracted_chunk_by_chunk(api, monkeypatch):
    """A document bigger than one prompt is split, merged and fully covered."""
    client, db, settings = api
    headers = login(client)
    settings.llm_base_url = "http://model.test/v1"
    settings.llm_api_key = SecretStr("stub")
    settings.llm_model = "stub"
    settings.llm_max_segments = 3
    graph = FakeGraph()
    client.app.state.graph = graph
    monkeypatch.setattr("app.worker.ChatModel", ChunkModel)

    body = "\n\n".join(
        f"第{index}段：Term{index} 是并发术语，用于测试分块。" for index in range(1, 21)
    )
    uploaded = client.post(
        "/api/v1/admin/documents",
        files={"file": ("large.md", body.encode())},
        data={"name": "分块样例"},
        headers=headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()["id"]

    worker = TextWorker(db, settings, graph)
    assert worker.process_once()
    assert worker.process_once()

    with db.session_factory() as session:
        document = session.get(Document, document_id)
        assert document.status == "TEXT_READY"
        assert document.extraction_status == "READY"
        assert document.processed_segments == 20
        assert document.extraction_progress == 100
        assert "共 7 块" in document.stage

    candidates = client.get(
        f"/api/v1/admin/documents/{document_id}/candidates",
        params={"status": "APPROVED"},
        headers=headers,
    ).json()
    assert candidates["total"] == 7
    assert client.get(
        f"/api/v1/admin/documents/{document_id}/candidates",
        params={"status": "PENDING"},
        headers=headers,
    ).json()["total"] == 0
    names = {item["name"] for item in candidates["items"]}
    assert names == {f"Term{index}" for index in range(1, 21, 3)}
    assert len(graph.knowledge) == 7


def test_extraction_is_skipped_without_model_config(api, monkeypatch):
    client, db, settings = api
    headers = login(client)
    graph = FakeGraph()
    client.app.state.graph = graph

    uploaded = client.post(
        "/api/v1/admin/documents",
        files={"file": ("notes.txt", "Redis 支持持久化。".encode())},
        headers=headers,
    )
    assert TextWorker(db, settings, graph).process_once()

    with db.session_factory() as session:
        document = session.get(Document, uploaded.json()["id"])
        assert document.extraction_status == "UNAVAILABLE"

    response = client.post(
        f"/api/v1/admin/documents/{uploaded.json()['id']}/extract", headers=headers
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MODEL_NOT_CONFIGURED"
