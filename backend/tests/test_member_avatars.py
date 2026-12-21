from io import BytesIO
from uuid import uuid4
import os

import pytest
from PIL import Image
from app.config import get_settings
from app.models import Member
from app.object_storage import client, ensure_bucket
from test_user_documents import member
from conftest import login

PATH = "/api/v1/user/profile/avatar"


def photo(color):
    buf = BytesIO()
    Image.new("RGB", (800, 600), color).save(buf, format="PNG")
    return buf.getvalue()


def exercise(api, monkeypatch, storage):
    c, db, cfg = api
    owner = member(c, monkeypatch, "avatar-owner@example.test")
    other = member(c, monkeypatch, "avatar-other@example.test")
    assert c.get(PATH, headers=owner).status_code == 404
    assert c.get(PATH).status_code == 401
    first = c.put(
        PATH, headers=owner, files={"avatar": ("photo.png", photo("red"), "image/png")}
    )
    assert first.status_code == 200, first.text
    user = first.json()["user"]
    version = user["avatarVersion"]
    assert version
    assert (
        c.get("/api/v1/user/auth/me", headers=owner).json()["user"]["avatarVersion"]
        == version
    )
    saved = c.get(PATH, headers=owner)
    assert saved.status_code == 200 and saved.headers["content-type"] == "image/jpeg"
    with Image.open(BytesIO(saved.content)) as image:
        assert image.size == (512, 512)
    assert c.get(PATH, headers=other).status_code == 404
    with db.session_factory() as session:
        row = session.get(Member, user["id"])
        old_key = row.avatar_key
        assert row.avatar_storage == storage
    bad = c.put(
        PATH, headers=owner, files={"avatar": ("fake.png", b"bad", "image/png")}
    )
    assert bad.status_code == 422
    assert c.get(PATH, headers=owner).content == saved.content
    second = c.put(
        PATH, headers=owner, files={"avatar": ("new.png", photo("blue"), "image/png")}
    )
    assert second.status_code == 200, second.text
    assert second.json()["user"]["avatarVersion"] != version
    assert c.get(PATH, headers=owner).content != saved.content
    if storage == "local":
        assert not (cfg.upload_dir / "avatars" / old_key).exists()
    else:
        assert old_key not in {
            obj.object_name for obj in client(cfg).list_objects(cfg.minio_avatar_bucket)
        }
    assert c.delete(PATH, headers=other).status_code == 200
    assert c.get(PATH, headers=owner).status_code == 200
    assert c.delete(PATH, headers=owner).json()["user"]["avatarVersion"] is None
    assert c.get(PATH, headers=owner).status_code == 404
    assert c.get(PATH, headers=login(c)).status_code == 401
    if storage == "local":
        assert not list((cfg.upload_dir / "avatars").glob("*"))
    else:
        assert not list(client(cfg).list_objects(cfg.minio_avatar_bucket))


def test_avatar_lifecycle(api, monkeypatch):
    exercise(api, monkeypatch, "local")


@pytest.mark.skipif(
    os.environ.get("RUN_MINIO_INTEGRATION") != "1", reason="requires local MinIO"
)
def test_avatar_minio(api, monkeypatch):
    _, _, cfg = api
    real = get_settings()
    cfg.minio_endpoint = real.minio_endpoint
    cfg.minio_root_user = real.minio_root_user
    cfg.minio_root_password = real.minio_root_password
    cfg.minio_secure = real.minio_secure
    cfg.minio_avatar_bucket = "test-avatars-" + uuid4().hex[:12]
    s3 = client(cfg)
    try:
        ensure_bucket(s3, cfg.minio_avatar_bucket)
        exercise(api, monkeypatch, "minio")
    finally:
        if s3.bucket_exists(cfg.minio_avatar_bucket):
            for obj in s3.list_objects(cfg.minio_avatar_bucket):
                s3.remove_object(cfg.minio_avatar_bucket, obj.object_name)
            s3.remove_bucket(cfg.minio_avatar_bucket)
