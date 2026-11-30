import logging
import os
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.identity import auth, manage
from app.reports import workflow
from app.security.fields import CryptographyUnavailable, configured_fields
from app.work import catalog, tasks

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    origin = os.environ["APP_ORIGIN"].rstrip("/")
    if not origin.startswith("https://"):
        raise RuntimeError("APP_ORIGIN must use HTTPS")

    app = FastAPI(title="Insurance Investigation", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True)
    app.state.origin = origin
    app.state.fields, app.state.cloud_auth = configured_fields()
    app.state.cipher = None if app.state.cloud_auth else Fernet(os.environ["AUTH_ENCRYPTION_KEY"].encode("ascii"))

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = uuid4()
        response = await call_next(request)
        response.headers["X-Request-ID"] = str(request.state.request_id)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    def invalid_input(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": "输入格式有误，请检查后重试。"})

    @app.exception_handler(CryptographyUnavailable)
    def cryptography_error(request: Request, exc: CryptographyUnavailable):
        logger.error("protected data unavailable request_id=%s", request.state.request_id)
        return JSONResponse(status_code=503, content={"detail": "敏感数据保护服务暂不可用，请联系管理员。"})

    @app.exception_handler(SQLAlchemyError)
    def database_error(request: Request, exc: SQLAlchemyError):
        sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
        if isinstance(exc, IntegrityError) and sqlstate == "23505":
            return JSONResponse(status_code=409, content={"detail": "此记录已存在，请刷新后重试。"})
        logger.error("database request failed request_id=%s sqlstate=%s", request.state.request_id, sqlstate)
        return JSONResponse(status_code=503, content={"detail": "数据操作失败，请稍后重试。"})

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(manage.router)
    app.include_router(catalog.router)
    app.include_router(tasks.router)
    app.include_router(workflow.router)
    return app
