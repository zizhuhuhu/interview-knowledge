import logging
import tempfile
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.db.mysql import MySQLDatabase
from app.db.neo4j import Neo4jDatabase
from app.auth import router as auth_router
from app.candidates import router as candidates_router
from app.catalog import router as catalog_router
from app.documents import router as documents_router
from app.errors import install_errors
from app.graph import GraphRepository
from app.worker import TextWorker

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, Literal["ok", "unavailable"]]


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or get_settings()
        config.request_temp_dir.mkdir(parents=True, exist_ok=True)
        previous_temp_dir = tempfile.tempdir
        tempfile.tempdir = str(config.request_temp_dir.resolve())
        mysql = MySQLDatabase(config)
        try:
            neo4j = Neo4jDatabase(config)
            try:
                app.state.databases = {"mysql": mysql, "neo4j": neo4j}
                app.state.settings = config
                app.state.graph = GraphRepository(neo4j)
                worker = (
                    TextWorker(mysql, config, app.state.graph)
                    if config.worker_enabled
                    else None
                )
                if worker:
                    worker.start()
                try:
                    yield
                finally:
                    if worker:
                        worker.close()
            finally:
                neo4j.close()
        finally:
            mysql.close()
            tempfile.tempdir = previous_temp_dir

    app = FastAPI(
        title="校招面试知识探索系统 API",
        version="0.2.0",
        description="管理端认证、知识库管理、文档与任务 API。",
        lifespan=lifespan,
        max_body_size=1024 * 1024,
    )
    install_errors(app)
    app.include_router(auth_router)
    app.include_router(catalog_router)
    app.include_router(documents_router)
    app.include_router(candidates_router)

    @app.get("/api/health/live", include_in_schema=False)
    @app.get("/health/live", tags=["health"])
    def liveness() -> dict[str, str]:
        """Only checks that the API process can serve a request."""
        return {"status": "ok"}

    @app.get("/api/health", response_model=HealthResponse, include_in_schema=False)
    @app.get(
        "/health",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse, "description": "数据库尚未就绪"}},
        tags=["health"],
    )
    def health(request: Request, response: Response) -> HealthResponse:
        """Query both databases; return 503 if either one is unavailable."""
        checks = {}
        for name, database in request.app.state.databases.items():
            try:
                checks[name] = "ok" if database.probe() else "unavailable"
            except Exception as exc:
                # Do not expose connection strings, passwords or exception details.
                logger.warning("Health probe failed: %s (%s)", name, type(exc).__name__)
                checks[name] = "unavailable"
        ready = all(value == "ok" for value in checks.values())
        response.status_code = 200 if ready else 503
        return HealthResponse(status="ok" if ready else "degraded", checks=checks)

    return app


app = create_app()
