"""Static document illustration assets stored in MinIO (or local fallback).

Markdown documents with figures rewrite local relative links to
``/api/v1/document-assets/<collection>/<path>``. Keeping storage private behind
this validated read-only endpoint preserves the existing object-storage boundary
and works cleanly through the frontend ``/api`` proxy.
"""

from __future__ import annotations

import logging
import mimetypes
import re
from pathlib import Path

from fastapi import APIRouter, Request, Response

from app.errors import AppError
from app.object_storage import backend_for, bucket, client, ensure_bucket

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/document-assets", tags=["文档插图资源"])

ALLOWED_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
_KEY_PREFIX = "assets/"


def validate_asset_path(asset_path: str) -> str:
    """Validate and normalize a relative asset path; reject traversal or unsafe types."""
    cleaned = (asset_path or "").strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or ".." in cleaned.split("/"):
        raise AppError(400, "INVALID_ASSET_PATH", "资源路径无效")
    parts = [part for part in cleaned.split("/") if part]
    if not parts or len(parts) > 8:
        raise AppError(400, "INVALID_ASSET_PATH", "资源路径无效")
    for part in parts:
        if part in {".", ".."} or not _SAFE_SEGMENT.fullmatch(part):
            raise AppError(400, "INVALID_ASSET_PATH", "资源路径包含非法字符")
    suffix = Path(parts[-1]).suffix.lower()
    if suffix not in ALLOWED_IMAGE_SUFFIXES:
        raise AppError(400, "UNSUPPORTED_ASSET", "仅支持常见位图图片资源")
    return "/".join(parts)


def sanitize_asset_segment(name: str) -> str:
    """Turn a filename with math symbols (e.g. ``y=sgnx.png``) into a URL-safe segment."""
    path = Path(name)
    stem = path.stem
    suffix = path.suffix.lower()
    stem = (
        stem.replace("=", "_eq_")
        .replace("^", "_pow_")
        .replace("+", "_plus_")
        .replace(" ", "_")
    )
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem)
    stem = re.sub(r"_+", "_", stem).strip("_") or "image"
    return f"{stem}{suffix}"


def _local_asset_file(settings, normalized_path: str) -> Path:
    root = (settings.upload_dir / "assets").resolve()
    target = (root / normalized_path).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise AppError(400, "INVALID_ASSET_PATH", "资源路径无效") from exc
    return target


def put_asset(settings, asset_path: str, source_file: Path, storage: str | None = None) -> str:
    """Store a document illustration in MinIO (or local uploads/assets)."""
    normalized = validate_asset_path(asset_path)
    target_storage = storage or backend_for(settings)
    media = mimetypes.guess_type(normalized)[0] or "application/octet-stream"
    if target_storage == "local":
        import shutil

        dest = _local_asset_file(settings, normalized)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_file, dest)
        return normalized
    s3 = client(settings)
    bucket_name = bucket(settings, "knowledge")
    ensure_bucket(s3, bucket_name)
    s3.fput_object(
        bucket_name,
        f"{_KEY_PREFIX}{normalized}",
        str(source_file),
        content_type=media,
    )
    return normalized


def read_asset_bytes(settings, asset_path: str) -> tuple[bytes, str]:
    normalized = validate_asset_path(asset_path)
    media = mimetypes.guess_type(normalized)[0] or "application/octet-stream"
    storage = backend_for(settings)
    if storage == "local":
        target = _local_asset_file(settings, normalized)
        if not target.is_file():
            raise AppError(404, "ASSET_NOT_FOUND", "图片资源不存在")
        return target.read_bytes(), media
    try:
        s3 = client(settings)
        response = s3.get_object(bucket(settings, "knowledge"), f"{_KEY_PREFIX}{normalized}")
        try:
            data = response.read()
        finally:
            response.close()
            response.release_conn()
        return data, media
    except Exception as exc:
        from minio.error import S3Error

        if isinstance(exc, S3Error) and exc.code in {"NoSuchKey", "NoSuchObject"}:
            raise AppError(404, "ASSET_NOT_FOUND", "图片资源不存在") from exc
        logger.warning("asset get failed path=%s type=%s", normalized, type(exc).__name__)
        raise AppError(503, "STORAGE_UNAVAILABLE", "图片存储服务暂不可用") from exc


@router.get("/{asset_path:path}")
def get_document_asset(request: Request, asset_path: str) -> Response:
    data, media = read_asset_bytes(request.app.state.settings, asset_path)
    return Response(
        data,
        media_type=media,
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )
