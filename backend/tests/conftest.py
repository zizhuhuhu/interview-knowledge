import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.auth import password_hash
from app.config import Settings
from app.db.base import Base
from app.models import AdminUser

PASSWORD = "test-only-password-strong"


@pytest.fixture
def api(monkeypatch, tmp_path):
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)

    class Database:
        session_factory = sessionmaker(engine, expire_on_commit=False)

        def probe(self):
            return True

        def close(self):
            pass

    db = Database()
    with db.session_factory() as session:
        session.add_all(
            [
                AdminUser(
                    id="test-admin",
                    username="admin",
                    password_hash=password_hash.hash(PASSWORD),
                    role="admin",
                ),
                AdminUser(
                    id="test-viewer",
                    username="viewer",
                    password_hash=password_hash.hash(PASSWORD),
                    role="viewer",
                ),
            ]
        )
        session.commit()
    monkeypatch.setattr(main, "MySQLDatabase", lambda _: db)
    monkeypatch.setattr(main, "Neo4jDatabase", lambda _: Database())
    settings = Settings(
        _env_file=None,
        mysql_password="test-only",
        neo4j_password="test-only",
        jwt_secret="t" * 48,
        upload_dir=tmp_path / "uploads",
        worker_enabled=False,
    )
    with TestClient(main.create_app(settings)) as client:
        yield client, db, settings
    engine.dispose()


def login(client, username="admin"):
    result = client.post(
        "/api/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert result.status_code == 200, result.text
    headers = {"Authorization": "Bearer " + result.json()["accessToken"]}
    client.headers.update(headers)
    return headers
