"""Private object storage with explicit legacy-local compatibility."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
import logging
import mimetypes

from fastapi import Response
from app.errors import AppError

logger = logging.getLogger(__name__)


def backend_for(settings):
    return "minio" if settings.minio_endpoint else "local"


def local_path(settings, key, kind="knowledge"):
    root = settings.upload_dir.resolve()
    if kind == "resume":
        root = root / "resumes"
    elif kind == "avatar":
        root = root / "avatars"
    path = (root / key).resolve()
    if path.parent != root or not key or Path(key).name != key:
        raise AppError(500, "FILE_PATH_ERROR", "文件路径异常")
    return path


def client(settings):
    if not settings.minio_endpoint:
        raise AppError(503, "STORAGE_UNAVAILABLE", "MinIO 尚未配置")
    from minio import Minio
    import urllib3
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_root_user,
        secret_key=settings.minio_root_password.get_secret_value(),
        secure=settings.minio_secure,
        http_client=urllib3.PoolManager(
            timeout=urllib3.Timeout(connect=5, read=30), retries=False
        ),
    )


def bucket(settings, kind):
    if kind == "avatar":
        return settings.minio_avatar_bucket
    return settings.minio_resume_bucket if kind == "resume" else settings.minio_knowledge_bucket


def ensure_bucket(s3, name):
    from minio.error import S3Error
    if not s3.bucket_exists(name):
        try:
            s3.make_bucket(name)
        except S3Error as exc:
            if exc.code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                raise


def put(settings, kind, key, path, storage):
    try:
        if storage == "local":
            target = local_path(settings, key, kind)
            if path.resolve() != target:
                import shutil
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
            return
        s3 = client(settings)
        name = bucket(settings, kind)
        ensure_bucket(s3, name)
        s3.fput_object(name, key, str(path), content_type="application/octet-stream")
    except Exception as exc:
        logger.warning("object put failed kind=%s type=%s", kind, type(exc).__name__)
        raise AppError(503, "STORAGE_UNAVAILABLE", "文件存储服务不可用") from exc


@contextmanager
def materialized(settings, kind, key, storage):
    if storage == "local":
        path = local_path(settings, key, kind)
        if not path.is_file():
            raise AppError(404, "FILE_NOT_FOUND", "原始文件不存在")
        yield path
        return
    with TemporaryDirectory(prefix="zhixu-object-") as folder:
        path = Path(folder) / ("source" + Path(key).suffix)
        try:
            client(settings).fget_object(bucket(settings, kind), key, str(path))
        except Exception as exc:
            logger.warning("object get failed kind=%s type=%s", kind, type(exc).__name__)
            raise AppError(503, "STORAGE_UNAVAILABLE", "原始文件暂时无法读取") from exc
        yield path


def remove(settings, kind, key, storage):
    try:
        if storage == "local":
            local_path(settings, key, kind).unlink(missing_ok=True)
        else:
            client(settings).remove_object(bucket(settings, kind), key)
    except Exception as exc:
        logger.warning("object delete failed kind=%s type=%s", kind, type(exc).__name__)
        raise AppError(503, "STORAGE_UNAVAILABLE", "文件删除失败，请重试") from exc


def cleanup(settings, kind, key, storage):
    try:
        remove(settings, kind, key, storage)
    except Exception:
        logger.error("orphan object cleanup failed kind=%s key=%s", kind, key)


def file_response(settings, kind, key, storage, filename):
    with materialized(settings, kind, key, storage) as path:
        data = path.read_bytes()
    media = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return Response(data, media_type=media, headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename, safe=""),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })
