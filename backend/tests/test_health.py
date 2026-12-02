import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings


@pytest.mark.parametrize("failed", [None, "mysql", "neo4j"])
def test_health_status_and_secret_redaction(monkeypatch, caplog, failed):
    probes = []
    closed = []

    def factory(name):
        class Database:
            def __init__(self, settings):
                pass

            def probe(self):
                probes.append(name)
                if name == failed:
                    raise RuntimeError("secret-password-should-never-appear")
                return True

            def close(self):
                closed.append(name)

        return Database

    monkeypatch.setattr(main, "MySQLDatabase", factory("mysql"))
    monkeypatch.setattr(main, "Neo4jDatabase", factory("neo4j"))
    settings = Settings(
        _env_file=None,
        mysql_password="test-only",
        neo4j_password="test-only",
        worker_enabled=False,
    )
    with TestClient(main.create_app(settings)) as client:
        response = client.get("/health")
        assert response.status_code == (503 if failed else 200)
        assert response.json() == {
            "status": "degraded" if failed else "ok",
            "checks": {
                name: "unavailable" if name == failed else "ok"
                for name in ("mysql", "neo4j")
            },
        }
        assert probes == ["mysql", "neo4j"]
        assert "secret-password-should-never-appear" not in response.text + caplog.text
        probes.clear()
        assert client.get("/health/live").status_code == 200
        assert probes == []
    assert sorted(closed) == ["mysql", "neo4j"]
