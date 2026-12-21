"""Validated cover images, stored separately from source documents."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import Response, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from app.errors import AppError
from app.object_storage import materialized, put

MAX_COVER_SIZE = 5 * 1024 * 1024
MAX_PIXELS = 20_000_000


def store_cover(settings, file: UploadFile, storage: str) -> str:
    try:
        data = file.file.read(MAX_COVER_SIZE + 1)
        if len(data) > MAX_COVER_SIZE:
            raise AppError(413, "COVER_TOO_LARGE", "封面不能超过 5 MB")
        try:
            with Image.open(BytesIO(data)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("unsupported image format")
                if source.width * source.height > MAX_PIXELS:
                    raise ValueError("image dimensions too large")
                source.verify()
            with Image.open(BytesIO(data)) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            Image.DecompressionBombError,
        ) as exc:
            raise AppError(
                422,
                "INVALID_COVER",
                "请选择有效的 JPG、PNG 或 WebP 图片（最多 2000 万像素）",
            ) from exc
        key = "cover-" + uuid4().hex + ".jpg"
        with TemporaryDirectory(prefix="zhixu-cover-") as folder:
            path = Path(folder) / key
            image.save(path, "JPEG", quality=88, optimize=True)
            put(settings, "knowledge", key, path, storage)
        return key
    finally:
        file.file.close()


def cover_response(settings, document) -> Response:
    if not document.cover_key:
        raise AppError(404, "COVER_NOT_FOUND", "文档没有封面")
    with materialized(
        settings, "knowledge", document.cover_key, document.storage_backend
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
