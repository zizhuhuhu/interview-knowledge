from io import BytesIO

from PIL import Image

from conftest import login
from test_user_documents import member
from app.models import Document


def picture(color):
    stream = BytesIO()
    Image.new("RGB", (320, 180), color).save(stream, format="PNG")
    return stream.getvalue()


def test_document_cover_lifecycle(api, monkeypatch):
    client, db, cfg = api
    user = member(client, monkeypatch, "covers@example.test")
    admin = login(client)
    base = "/api/v1/admin/documents"
    result = client.post(
        base,
        headers=admin,
        files={
            "file": ("notes.md", b"Java collections"),
            "cover": ("cover.png", picture("red"), "image/png"),
        },
    )
    assert result.status_code == 201, result.text
    doc = result.json()
    assert doc["hasCover"] is True
    path = f"{base}/{doc['id']}/cover"
    member_path = f"/api/v1/user/space/documents/{doc['id']}/cover"
    assert client.get(path, headers=admin).headers["content-type"] == "image/jpeg"
    assert client.get(path, headers=user).status_code in (401, 403)
    view = client.get("/api/v1/user/space", headers=user)
    assert view.status_code == 200, view.text
    assert view.json()["documents"][0]["hasCover"] is True
    old = client.get(member_path, headers=user)
    assert old.status_code == 200
    assert old.headers["content-type"] == "image/jpeg"
    with db.session_factory() as session:
        first_key = session.get(Document, doc["id"]).cover_key
    assert (cfg.upload_dir / first_key).exists()
    assert client.put(
        path, headers=user, files={"cover": ("new.png", picture("blue"))}
    ).status_code in (401, 403)
    invalid = client.put(
        path, headers=admin, files={"cover": ("fake.png", b"not image")}
    )
    assert invalid.status_code == 422, invalid.text
    assert client.get(member_path, headers=user).content == old.content
    updated = client.put(
        path, headers=admin, files={"cover": ("new.png", picture("blue"))}
    )
    assert updated.status_code == 200, updated.text
    assert client.get(member_path, headers=user).content != old.content
    assert not (cfg.upload_dir / first_key).exists()
    assert client.delete(path, headers=admin).status_code == 204
    assert client.get(member_path, headers=user).status_code == 404
    assert not list(cfg.upload_dir.glob("cover-*"))
    no_cover = client.post(base, headers=admin, files={"file": ("other.md", b"Redis")})
    assert no_cover.status_code == 201, no_cover.text
    assert not no_cover.json()["hasCover"]
    bad_upload = client.post(
        base,
        headers=admin,
        files={
            "file": ("bad.md", b"test"),
            "cover": ("bad.png", b"invalid"),
        },
    )
    assert bad_upload.status_code == 422, bad_upload.text
    assert client.get(base, headers=admin).json()["total"] == 2
    assert len(list(cfg.upload_dir.glob("*.md"))) == 2
