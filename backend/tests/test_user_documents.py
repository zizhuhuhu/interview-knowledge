from io import BytesIO
from datetime import datetime, timedelta

from uuid import uuid4
import os

import pytest
from docx import Document as DocxDocument
from sqlalchemy import select

from app import member_mail
from app.config import get_settings
from app.models import AuditLog, Document, UserDocument
from app.object_storage import client, ensure_bucket
from app.worker import TextWorker
from conftest import login


def docx_bytes():
    out = BytesIO()
    document = DocxDocument()
    document.add_paragraph("Java Redis MySQL interview resume")
    document.save(out)
    return out.getvalue()


def member(c, monkeypatch, email):
    codes = []
    monkeypatch.setattr(
        member_mail, "deliver", lambda *args: codes.append(args[-1]) or "smtp"
    )
    assert (
        c.post(
            "/api/v1/user/auth/code", json={"email": email, "purpose": "register"}
        ).status_code
        == 200
    )
    result = c.post(
        "/api/v1/user/auth/register",
        json={
            "email": email,
            "password": "member-password-123",
            "displayName": "Test member",
            "code": codes[-1],
        },
    )
    assert result.status_code == 201, result.text
    return {"Authorization": "Bearer " + result.json()["accessToken"]}


def exercise(c, db, cfg, monkeypatch, storage):
    a = member(c, monkeypatch, "a@example.test")
    b = member(c, monkeypatch, "b@example.test")
    body = docx_bytes()
    user = "/api/v1/user/documents"
    admin = "/api/v1/admin/user-documents"
    assert c.get(user).status_code == 401
    assert c.post(user, headers=a, files={"file": ("bad.exe", b"x")}).status_code == 422
    assert (
        c.post(user, headers=a, files={"file": ("bad.pdf", b"wrong")}).status_code
        == 422
    )
    result = c.post(user, headers=a, files={"file": ("resume.docx", body)})
    assert result.status_code == 201, result.text
    row = result.json()
    assert row["storage"] == storage
    assert c.get(user, headers=a).json()["total"] == 1
    assert c.get(user, headers=b).json()["total"] == 0
    path = user + "/" + row["id"]
    assert c.get(path + "/file", headers=a).content == body
    assert "Redis" in c.get(path + "/preview", headers=a).json()["text"]
    for suffix in ("/file", "/preview"):
        assert c.get(path + suffix, headers=b).status_code == 404
    assert c.delete(path, headers=b).status_code == 404
    assert c.get(admin, headers=a).status_code in (401, 403)
    h = login(c)
    assert c.get(user, headers=h).status_code == 401
    listed = c.get(admin + "?q=a@example.test", headers=h).json()
    assert listed["total"] == 1 and listed["items"][0]["ownerEmail"] == "a@example.test"
    admin_path = admin + "/" + row["id"]
    assert c.get(admin_path + "/file", headers=h).content == body
    assert "Redis" in c.get(admin_path + "/preview", headers=h).json()["text"]
    assert c.get("/api/v1/admin/documents", headers=h).json()["total"] == 0
    assert c.delete(admin_path, headers=h).status_code == 204
    assert c.get(path + "/file", headers=a).status_code == 404
    assert c.get(user, headers=a).json()["total"] == 0
    with db.session_factory() as session:
        assert session.get(UserDocument, row["id"]) is None
        actions = set(session.scalars(select(AuditLog.action)))
        assert {"resume.download", "resume.preview", "resume.delete"} <= actions
    # Upload a second resume and check owner deletion.
    result = c.post(user, headers=a, files={"file": ("second.docx", body)})
    assert result.status_code == 201, result.text
    assert c.delete(user + "/" + result.json()["id"], headers=a).status_code == 204
    assert c.get(admin, headers=h).json()["total"] == 0
    # Public document workflow still uses the same parsing and download APIs.
    public = c.post(
        "/api/v1/admin/documents", headers=h, files={"file": ("notes.docx", body)}
    )
    assert public.status_code == 201, public.text
    public_id = public.json()["id"]
    assert public.json()["storageBackend"] == storage
    assert TextWorker(db, cfg).process_once()
    base = "/api/v1/admin/documents/" + public_id
    assert c.get(base, headers=h).json()["status"] == "TEXT_READY"
    assert c.get(base + "/file", headers=h).content == body
    assert c.get(base + "/file", headers=a).status_code in (401, 403)
    if storage == "minio":
        assert not list(cfg.upload_dir.glob("*.docx"))
        s3 = client(cfg)
        assert len(list(s3.list_objects(cfg.minio_knowledge_bucket))) == 1
        assert list(s3.list_objects(cfg.minio_resume_bucket)) == []
    else:
        assert list((cfg.upload_dir / "resumes").glob("*")) == []


def test_resume_storage_and_permissions(api, monkeypatch):
    exercise(*api, monkeypatch, "local")


@pytest.mark.skipif(
    os.environ.get("RUN_MINIO_INTEGRATION") != "1", reason="requires local MinIO"
)
def test_minio_end_to_end(api, monkeypatch):
    c, db, cfg = api
    real = get_settings()
    cfg.minio_endpoint = real.minio_endpoint
    cfg.minio_root_user = real.minio_root_user
    cfg.minio_root_password = real.minio_root_password
    cfg.minio_secure = real.minio_secure
    cfg.minio_knowledge_bucket = "test-knowledge-" + uuid4().hex[:12]
    cfg.minio_resume_bucket = "test-resumes-" + uuid4().hex[:12]
    s3 = client(cfg)
    names = [cfg.minio_knowledge_bucket, cfg.minio_resume_bucket]
    try:
        for name in names:
            ensure_bucket(s3, name)
        exercise(c, db, cfg, monkeypatch, "minio")
    finally:
        for name in names:
            if s3.bucket_exists(name):
                for obj in s3.list_objects(name, recursive=True):
                    s3.remove_object(name, obj.object_name)
                s3.remove_bucket(name)


def test_profile_and_password(api, monkeypatch):
    c, db, cfg = api
    a = member(c, monkeypatch, "profile@example.test")
    response = c.patch(
        "/api/v1/user/profile", headers=a, json={"displayName": "New nickname"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["displayName"] == "New nickname"
    assert (
        c.patch(
            "/api/v1/user/profile", headers=a, json={"displayName": "   "}
        ).status_code
        == 422
    )
    path = "/api/v1/user/profile/password"
    assert (
        c.post(
            path,
            headers=a,
            json={"currentPassword": "wrong", "newPassword": "new-password-123"},
        ).status_code
        == 400
    )
    assert (
        c.post(
            path,
            headers=a,
            json={
                "currentPassword": "member-password-123",
                "newPassword": "new-password-123",
            },
        ).status_code
        == 204
    )
    assert c.get("/api/v1/user/auth/me", headers=a).status_code == 401
    result = c.post(
        "/api/v1/user/auth/login",
        json={"email": "profile@example.test", "password": "new-password-123"},
    )
    assert result.status_code == 200
    assert result.json()["user"]["displayName"] == "New nickname"


def test_admin_resume_filters(api, monkeypatch):
    c, db, cfg = api
    owner = member(c, monkeypatch, "filter@example.test")
    admin_headers = login(c)
    path = "/api/v1/user/documents"
    uploaded = c.post(
        path, headers=owner, files={"file": ("filter-resume.docx", docx_bytes())}
    )
    assert uploaded.status_code == 201, uploaded.text
    admin = "/api/v1/admin/user-documents"
    assert c.get(admin + "?fileType=DOCX", headers=admin_headers).json()["total"] == 1
    assert c.get(admin + "?fileType=PDF", headers=admin_headers).json()["total"] == 0
    assert c.get(admin + "?status=UPLOADED", headers=admin_headers).json()["total"] == 1
    assert (
        c.get(admin + "?q=filter@example.test", headers=admin_headers).json()["total"]
        == 1
    )

    created = datetime.fromisoformat(
        uploaded.json()["createdAt"].replace("Z", "+00:00")
    )
    before = (created - timedelta(days=1)).isoformat()
    after = (created + timedelta(days=1)).isoformat()
    after_later = (created + timedelta(days=2)).isoformat()
    assert (
        c.get(
            admin, headers=admin_headers, params={"dateFrom": before, "dateTo": after}
        ).json()["total"]
        == 1
    )
    assert (
        c.get(
            admin,
            headers=admin_headers,
            params={"dateFrom": after, "dateTo": after_later},
        ).json()["total"]
        == 0
    )
    assert (
        c.get(
            admin, headers=admin_headers, params={"dateFrom": after, "dateTo": before}
        ).status_code
        == 422
    )

    with db.session_factory() as session:
        row = session.get(UserDocument, uploaded.json()["id"])
        row.status = "DELETE_PENDING"
        session.commit()
    assert (
        c.get(admin + "?status=DELETE_PENDING", headers=admin_headers).json()["total"]
        == 1
    )
    assert c.get(admin + "?status=UPLOADED", headers=admin_headers).json()["total"] == 0
    assert (
        c.delete(admin + "/" + uploaded.json()["id"], headers=admin_headers).status_code
        == 204
    )


def test_member_space_is_separate_and_owner_scoped(api, monkeypatch):
    c, db, cfg = api
    owner = member(c, monkeypatch, "space-owner@example.test")
    other = member(c, monkeypatch, "space-other@example.test")
    uploaded = c.post(
        "/api/v1/user/documents",
        headers=owner,
        files={"file": ("my-resume.docx", docx_bytes())},
    )
    assert uploaded.status_code == 201, uploaded.text
    with db.session_factory() as session:
        session.add(
            Document(
                id="public-space-doc",
                name="Java 基础知识",
                original_name="java.docx",
                object_key="java.docx",
                byte_size=128,
                sha256="a" * 64,
                uploaded_by="test-admin",
                knowledge_ids=["public-node"],
                relation_ids=[],
            )
        )
        session.commit()

    class Graph:
        def list_nodes(self, label, page, page_size, **kwargs):
            if label == "Knowledge" and kwargs.get("ids") == ["public-node"]:
                return (
                    [
                        {
                            "id": "public-node",
                            "name": "HashMap",
                            "semanticKey": "java:hashmap",
                            "aliases": "",
                            "scope": "Java",
                            "topic": "集合",
                            "sectionPath": "",
                            "topicOrder": 1,
                            "summary": "哈希表实现的 Map。",
                            "content": "",
                            "applicability": "",
                            "sourceId": "",
                            "status": "PUBLISHED",
                            "updatedAt": "2026-12-13T00:00:00Z",
                        }
                    ],
                    1,
                )
            return [], 0

        def list_relations(self, page, page_size, q="", kind=""):
            return [], 0

        def get(self, label, resource_id):
            if label == "Knowledge" and resource_id == "public-node":
                return {"id": "public-node", "name": "HashMap", "status": "PUBLISHED"}
            raise AssertionError("unexpected graph lookup")

    c.app.state.graph = Graph()
    space = c.get("/api/v1/user/space", headers=owner)
    assert space.status_code == 200, space.text
    assert [row["id"] for row in space.json()["documents"]] == ["public-space-doc"]
    assert [row["id"] for row in space.json()["resumes"]] == [uploaded.json()["id"]]

    graph = c.get("/api/v1/user/space/documents/public-space-doc/graph", headers=owner)
    assert graph.status_code == 200, graph.text
    assert graph.json()["knowledge"][0]["id"] == "public-node"
    assert graph.json()["sourceKind"] == "DOCUMENT"

    learning = c.get(
        "/api/v1/user/knowledge/public-node/learning",
        params={"documentId": "public-space-doc"},
        headers=owner,
    )
    assert learning.status_code == 200, learning.text
    denied_learning = c.get(
        "/api/v1/user/knowledge/public-node/learning",
        params={"documentId": "not-a-public-document"},
        headers=owner,
    )
    assert denied_learning.status_code == 404
    reading = c.get(
        "/api/v1/user/knowledge/public-node/reading",
        params={"documentId": "public-space-doc"},
        headers=owner,
    )
    assert reading.status_code == 200, reading.text

    personal = c.get(
        f"/api/v1/user/space/resumes/{uploaded.json()['id']}/graph", headers=owner
    )
    assert personal.status_code == 200
    assert personal.json()["status"] == "QUEUED"
    assert personal.json()["knowledge"] == []

    assert c.get("/api/v1/user/space", headers=other).json()["resumes"] == []
    assert (
        c.get(
            f"/api/v1/user/space/resumes/{uploaded.json()['id']}/graph", headers=other
        ).status_code
        == 404
    )
    assert c.get("/api/v1/admin/documents", headers=owner).status_code in (401, 403)
    assert c.get("/api/v1/user/space", headers=login(c)).status_code == 401
