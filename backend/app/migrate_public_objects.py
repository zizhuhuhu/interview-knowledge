"""Copy legacy public source bytes to MinIO, verify SHA-256, then switch metadata.
Original local bytes are deliberately retained as a rollback backup.
Run from backend: python -m app.migrate_public_objects
"""
import hashlib
from sqlalchemy import select
from app.config import get_settings
from app.db.mysql import MySQLDatabase
from app.models import Document, ParseTask
from app.object_storage import local_path, put, materialized

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def main():
    cfg = get_settings()
    if not cfg.minio_endpoint:
        raise SystemExit("MinIO not configured")
    db = MySQLDatabase(cfg)
    try:
        with db.session_factory() as s:
            ids = list(s.scalars(select(Document.id).where(Document.storage_backend == "local",
                Document.deleted_at.is_(None))))
        for identifier in ids:
            with db.session_factory() as s:
                row = s.get(Document, identifier, with_for_update=True)
                if not row or row.storage_backend != "local" or row.deleted_at:
                    continue
                if s.scalar(select(ParseTask.id).where(ParseTask.document_id == identifier,
                    ParseTask.status.in_(["QUEUED", "RUNNING"])).limit(1)):
                    print("SKIP active task", identifier)
                    continue
                path = local_path(cfg, row.object_key)
                if not path.is_file() or digest(path) != row.sha256:
                    print("SKIP missing/hash mismatch", identifier)
                    continue
                put(cfg, "knowledge", row.object_key, path, "minio")
                with materialized(cfg, "knowledge", row.object_key, "minio") as downloaded:
                    if digest(downloaded) != row.sha256:
                        raise RuntimeError("Remote hash mismatch " + identifier)
                row.storage_backend = "minio"
                s.commit()
                print("MIGRATED", identifier)
    finally:
        db.close()

if __name__ == "__main__":
    main()
