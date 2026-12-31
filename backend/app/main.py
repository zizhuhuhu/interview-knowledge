import logging
import tempfile
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel

from app.auth import router as auth_router
from app.candidates import router as candidates_router
from app.catalog import router as catalog_router
from app.config import Settings, get_settings
from app.db.mysql import MySQLDatabase
from app.db.neo4j import Neo4jDatabase
from app.documents import router as documents_router
from app.document_assets import router as document_assets_router
from app.errors import install_errors
from app.graph import GraphRepository
from app.learning_api import router as learning_router
from app.learning_generator_factory import build_generator
from app.learning_worker import LearningWorker
from app.reading import router as reading_router
from app.resume_worker import ResumeParseWorker
from app.worker import TextWorker
from app.members import router as members_router
from app.member_avatars import router as member_avatars_router
from app.user_documents import router as user_documents_router
from app.user_space import router as user_space_router
from app.user_learning import router as user_learning_router

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, Literal["ok", "unavailable"]]


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or get_settings()
        config.request_temp_dir.mkdir(parents=True, exist_ok=True)
        if config.minio_endpoint:
            try:
                from app.object_storage import client, bucket, ensure_bucket
                s3 = client(config)
                for kind in ("knowledge", "resume", "avatar"):
                    ensure_bucket(s3, bucket(config, kind))
            except Exception as exc:
                logger.warning("MinIO startup probe failed (%s)", type(exc).__name__)
        previous_temp_dir = tempfile.tempdir
        tempfile.tempdir = str(config.request_temp_dir.resolve())
        mysql = MySQLDatabase(config)
        try:
            neo4j = Neo4jDatabase(config)
            try:
                app.state.databases = {"mysql": mysql, "neo4j": neo4j}
                app.state.settings = config
                app.state.graph = GraphRepository(neo4j)
                # A generator exists only when a model is actually configured;
                # otherwise job creation reports MODEL_UNAVAILABLE instead of faking.
                generator = (
                    build_generator(config, mysql, app.state.graph)
                    if config.learning_generation_enabled
                    else None
                )
                app.state.learning_generator = generator
                worker = (
                    TextWorker(mysql, config, app.state.graph)
                    if config.worker_enabled
                    else None
                )
                resume_worker = (
                    ResumeParseWorker(mysql, config, app.state.graph)
                    if config.worker_enabled
                    else None
                )
                learning_worker = (
                    LearningWorker(
                        mysql,
                        config,
                        app.state.graph,
                        generator,
                        generator_factory=lambda: build_generator(
                            config, mysql, app.state.graph
                        ),
                    )
                    if generator and config.worker_enabled
                    else None
                )
                if learning_worker:
                    learning_worker.start()
                if worker:
                    worker.start()
                if resume_worker:
                    resume_worker.start()
                try:
                    yield
                finally:
                    if learning_worker:
                        learning_worker.close()
                    if resume_worker:
                        resume_worker.close()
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
        description="管理端与用户端认证、知识库管理、用户知识空间和学习 API。",
        lifespan=lifespan,
        max_body_size=1024 * 1024,
    )
    install_errors(app)
    app.include_router(auth_router)
    app.include_router(members_router)
    app.include_router(member_avatars_router)
    app.include_router(user_documents_router)
    app.include_router(user_space_router)
    app.include_router(user_learning_router)
    app.include_router(catalog_router)
    app.include_router(documents_router)
    app.include_router(document_assets_router)
    app.include_router(candidates_router)
    app.include_router(learning_router)
    app.include_router(reading_router)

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
        if request.app.state.settings.minio_endpoint:
            try:
                from app.object_storage import client, bucket
                config = request.app.state.settings
                s3 = client(config)
                checks["minio"] = "ok" if all(s3.bucket_exists(bucket(config, kind)) for kind in ("knowledge", "resume", "avatar")) else "unavailable"
            except Exception as exc:
                logger.warning("Health probe failed: minio (%s)", type(exc).__name__)
                checks["minio"] = "unavailable"
        ready = all(value == "ok" for value in checks.values())
        response.status_code = 200 if ready else 503
        return HealthResponse(status="ok" if ready else "degraded", checks=checks)

    return app


app = create_app()
