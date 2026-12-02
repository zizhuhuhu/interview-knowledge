from io import BytesIO
from datetime import timedelta

from docx import Document as DocxDocument
from sqlalchemy import select

from app.models import ParseTask, utcnow
from app.worker import TextWorker
from conftest import login


def document_bytes():
    document = DocxDocument()
    document.add_paragraph(
        "HashMap uses a hash table. Java collections interview notes."
    )
    content = BytesIO()
    document.save(content)
    return content.getvalue()


def test_upload_extract_download_and_soft_delete(api):
    client, db, settings = api
    headers = login(client)
    content = document_bytes()
    response = client.post(
        "/api/v1/admin/documents",
        files={"file": ("notes.docx", content)},
        data={"name": "集合笔记"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    doc = response.json()
    assert doc["status"] == "QUEUED" and doc["knowledgeIds"] == []
    worker = TextWorker(db, settings)
    assert worker.process_once()
    result = client.get(f"/api/v1/admin/documents/{doc['id']}").json()
    assert result["status"] == "TEXT_READY" and result["segments"] == 1
    assert result["knowledgeIds"] == [] and result["relationIds"] == []
    segments = client.get(f"/api/v1/admin/documents/{doc['id']}/segments").json()
    assert "HashMap" in segments["items"][0]["text"]
    file = client.get(f"/api/v1/admin/documents/{doc['id']}/file")
    assert file.content == content
    assert client.get("/api/v1/admin/documents?pageSize=1&q=集合").json()["total"] == 1
    assert (
        client.delete(
            f"/api/v1/admin/documents/{doc['id']}", headers=headers
        ).status_code
        == 204
    )
    assert client.get(f"/api/v1/admin/documents/{doc['id']}/file").status_code == 404
    assert list(settings.upload_dir.iterdir())  # soft delete retains original bytes


def test_file_type_container_and_bearer_validation(api):
    client, _, settings = api
    headers = login(client)
    assert (
        client.post(
            "/api/v1/admin/documents",
            files={"file": ("bad.exe", b"123")},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/admin/documents",
            files={"file": ("bad.docx", b"not a zip")},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/admin/documents",
            files={"file": ("bad.pdf", b"not a pdf")},
            headers=headers,
        ).status_code
        == 422
    )
    client.headers.pop("Authorization", None)
    assert (
        client.post(
            "/api/v1/admin/documents", files={"file": ("notes.docx", document_bytes())}
        ).status_code
        == 401
    )
    assert not list(settings.upload_dir.glob("*"))


def test_parse_is_idempotent_and_expired_lease_recovers(api):
    client, db, settings = api
    headers = login(client)
    doc = client.post(
        "/api/v1/admin/documents",
        files={"file": ("notes.docx", document_bytes())},
        headers=headers,
    ).json()
    path = f"/api/v1/admin/documents/{doc['id']}/parse"
    first = client.post(path, headers=headers)
    second = client.post(path, headers=headers)
    assert first.status_code == second.status_code == 202
    assert first.json()["id"] == second.json()["id"]
    with db.session_factory() as session:
        task = session.scalar(select(ParseTask))
        task.status, task.lease_until = "RUNNING", utcnow() - timedelta(seconds=1)
        session.commit()
    assert TextWorker(db, settings).process_once()
    assert (
        client.get(f"/api/v1/admin/documents/{doc['id']}").json()["status"]
        == "TEXT_READY"
    )


def test_oversized_upload_is_rejected_and_removed(api):
    client, _, settings = api
    headers = login(client)
    response = client.post(
        "/api/v1/admin/documents",
        files={"file": ("too-large.docx", b"x" * (20 * 1024 * 1024 + 1))},
        headers=headers,
    )
    assert response.status_code == 413
    assert not list(settings.upload_dir.glob("*"))


def test_unreadable_pdf_fails_without_fake_graph_results(api):
    from pypdf import PdfWriter

    client, db, settings = api
    headers = login(client)
    content = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(content)
    response = client.post(
        "/api/v1/admin/documents",
        files={"file": ("blank.pdf", content.getvalue())},
        headers=headers,
    )
    assert response.status_code == 201
    TextWorker(db, settings).process_once()
    result = client.get(f"/api/v1/admin/documents/{response.json()['id']}").json()
    assert result["status"] == "FAILED"
    assert result["knowledgeIds"] == [] and result["relationIds"] == []
