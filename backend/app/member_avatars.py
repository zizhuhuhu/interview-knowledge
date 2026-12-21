"""Authenticated member avatar management. No public object URLs."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from app.auth import origin_check
from app.dependencies import Db
from app.errors import AppError
from app.members import MeView, current_member, view
from app.models import Member
from app.object_storage import backend_for, cleanup, materialized, put

router = APIRouter(prefix="/api/v1/user/profile", tags=["用户头像"])
CurrentMember = Annotated[Member, Depends(current_member)]
MAX_BYTES = 5 * 1024 * 1024


def normalize(file: UploadFile) -> Image.Image:
    try:
        data = file.file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise AppError(413, "AVATAR_TOO_LARGE", "头像不能超过 5 MB")
        try:
            with Image.open(BytesIO(data)) as source:
                if (
                    source.format not in {"JPEG", "PNG", "WEBP"}
                    or source.width * source.height > 20_000_000
                ):
                    raise ValueError("unsupported image")
                source.verify()
            with Image.open(BytesIO(data)) as source:
                image = ImageOps.exif_transpose(source).convert("RGBA")
                # Composite transparent images on a neutral background and strip metadata.
                background = Image.new("RGB", image.size, "white")
                background.paste(image, mask=image.getchannel("A"))
                return ImageOps.fit(
                    background, (512, 512), method=Image.Resampling.LANCZOS
                )
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            Image.DecompressionBombError,
        ) as exc:
            raise AppError(
                422, "INVALID_AVATAR", "请选择有效的 JPG、PNG 或 WebP 图片"
            ) from exc
    finally:
        file.file.close()


def locked_member(db, user):
    row = db.get(Member, user.id, with_for_update=True, populate_existing=True)
    if not row or not row.is_active:
        raise AppError(401, "REVOKED", "登录已失效")
    return row


@router.get("/avatar")
def read_avatar(request: Request, user: CurrentMember) -> Response:
    if not user.avatar_key:
        raise AppError(404, "AVATAR_NOT_FOUND", "尚未上传头像")
    with materialized(
        request.app.state.settings, "avatar", user.avatar_key, user.avatar_storage
    ) as path:
        data = path.read_bytes()
    return Response(
        data,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.put(
    "/avatar",
    max_body_size=6 * 1024 * 1024,
    form_limits={"max_files": 1, "max_fields": 0, "max_part_size": 5000},
)
def upload_avatar(
    request: Request, db: Db, user: CurrentMember, avatar: Annotated[UploadFile, File()]
) -> MeView:
    origin_check(request)
    image = normalize(avatar)
    settings = request.app.state.settings
    row = locked_member(db, user)
    previous, previous_storage = row.avatar_key, row.avatar_storage
    storage = backend_for(settings)
    key = "avatar-" + uuid4().hex + ".jpg"
    try:
        with TemporaryDirectory(prefix="zhixu-avatar-") as directory:
            path = Path(directory) / key
            image.save(path, "JPEG", quality=90, optimize=True)
            put(settings, "avatar", key, path, storage)
        row.avatar_key, row.avatar_storage = key, storage
        result = MeView(user=view(row))
        db.commit()
    except Exception:
        db.rollback()
        cleanup(settings, "avatar", key, storage)
        raise
    if previous:
        cleanup(settings, "avatar", previous, previous_storage)
    return result


@router.delete("/avatar")
def delete_avatar(request: Request, db: Db, user: CurrentMember) -> MeView:
    origin_check(request)
    row = locked_member(db, user)
    previous, storage = row.avatar_key, row.avatar_storage
    row.avatar_key = row.avatar_storage = None
    result = MeView(user=view(row))
    db.commit()
    if previous:
        cleanup(request.app.state.settings, "avatar", previous, storage)
    return result
