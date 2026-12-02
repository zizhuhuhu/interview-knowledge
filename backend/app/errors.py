import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from neo4j.exceptions import Neo4jError, ServiceUnavailable, SessionExpired
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def install_errors(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def response(request: Request, status: int, code: str, message: str, **extra):
        return JSONResponse(
            status_code=status,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "requestId": getattr(request.state, "request_id", ""),
                    **extra,
                }
            },
        )

    @app.exception_handler(AppError)
    async def application_error(request: Request, exc: AppError):
        return response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never return request input, passwords or Pydantic error context.
        fields = [
            {"field": ".".join(map(str, e["loc"])), "type": e["type"]}
            for e in exc.errors()
        ]
        return response(
            request, 422, "VALIDATION_ERROR", "请检查填写内容", fields=fields
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        messages = {404: "接口或资源不存在", 405: "请求方法不支持", 413: "请求内容过大"}
        return response(
            request,
            exc.status_code,
            f"HTTP_{exc.status_code}",
            messages.get(exc.status_code, "请求无法处理"),
        )

    @app.exception_handler(IntegrityError)
    async def conflict(request: Request, exc: IntegrityError):
        return response(request, 409, "CONFLICT", "数据已存在或仍被引用")

    async def dependency_error(request: Request, exc: Exception):
        logger.warning(
            "dependency failure %s request=%s",
            type(exc).__name__,
            request.state.request_id,
        )
        if isinstance(exc, Neo4jError) and "Constraint" in (exc.code or ""):
            return response(request, 409, "CONFLICT", "标识已存在或数据仍被引用")
        return response(
            request, 503, "DEPENDENCY_UNAVAILABLE", "数据服务暂时不可用，请稍后重试"
        )

    for exception in (SQLAlchemyError, Neo4jError, ServiceUnavailable, SessionExpired):
        app.add_exception_handler(exception, dependency_error)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        logger.error(
            "unexpected %s request=%s",
            type(exc).__name__,
            getattr(request.state, "request_id", ""),
        )
        return response(
            request, 500, "INTERNAL_ERROR", "服务处理失败，请凭请求编号排查"
        )
