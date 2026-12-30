"""DataSentinel FastAPI application entry point (Foundation)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.analytics import router as analytics_router
from app.api.audit import router as audit_router
from app.api.classifications import router as classifications_router
from app.api.health import router as health_router
from app.api.policies import router as policies_router
from app.api.remediations import router as remediations_router
from app.api.scans import router as scans_router
from app.api.sources import router as sources_router
from app.core.config import get_settings
from app.core.exceptions import DataSentinelError
from app.core.logging_config import configure_logging
from app.database.connection import engine
from app.database.init_db import init_database
from app.schemas.common import ErrorResponse

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Configure safe logging and verify database schema on startup."""
    configure_logging(settings.log_level)
    logger.info(
        "Starting %s v%s (env=%s, db_dialect=%s).",
        settings.app_name,
        settings.app_version,
        settings.environment,
        engine.dialect.name,
    )
    try:
        tables = init_database(engine)
        logger.info("Startup schema verification completed (%d tables).", len(tables))
    except Exception:
        logger.exception(
            "Startup database initialization failed; /health will report degraded status."
        )

    yield

    engine.dispose()
    logger.info("Shutting down %s; database engine disposed.", settings.app_name)


def _error_response(
    *,
    status_code: int,
    error: str,
    detail: str,
    metadata: dict | None = None,
) -> JSONResponse:
    payload = ErrorResponse(
        error=error,
        detail=detail,
        status_code=status_code,
        metadata=metadata,
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump())


def create_app() -> FastAPI:
    """Create and configure the DataSentinel FastAPI application instance."""
    application = FastAPI(
        title=settings.app_name,
        description=(
            "Data Governance & Privacy Intelligence platform for source discovery, "
            "privacy-safe profiling, context-aware deterministic PII classification, "
            "policy evaluation, human review, remediation, and immutable-style auditing."
        ),
        version=settings.app_version,
        lifespan=lifespan,
    )

    @application.exception_handler(DataSentinelError)
    async def handle_domain_error(
        _request: Request,
        exc: DataSentinelError,
    ) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error=exc.error_code,
            detail=exc.message,
        )

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        # Omit raw input values so sensitive payloads cannot be echoed back in 422 errors.
        sanitized_errors = [
            {
                "loc": err.get("loc"),
                "msg": err.get("msg"),
                "type": err.get("type"),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error="validation_error",
            detail="Request validation failed.",
            metadata={"errors": jsonable_encoder(sanitized_errors)},
        )

    @application.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error="http_error",
            detail=str(exc.detail),
        )

    @application.exception_handler(SQLAlchemyError)
    async def handle_database_error(
        _request: Request,
        _exc: SQLAlchemyError,
    ) -> JSONResponse:
        logger.exception("Unhandled database error during request processing.")
        return _error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error="database_error",
            detail="A database error occurred while processing the request.",
        )

    @application.exception_handler(Exception)
    async def handle_unexpected_error(
        _request: Request,
        _exc: Exception,
    ) -> JSONResponse:
        logger.exception("Unhandled server error during request processing.")
        return _error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error="internal_server_error",
            detail="An unexpected server error occurred.",
        )

    application.include_router(health_router)
    application.include_router(sources_router, prefix=settings.api_prefix)
    application.include_router(scans_router, prefix=settings.api_prefix)
    application.include_router(classifications_router, prefix=settings.api_prefix)
    application.include_router(policies_router, prefix=settings.api_prefix)
    application.include_router(remediations_router, prefix=settings.api_prefix)
    application.include_router(analytics_router, prefix=settings.api_prefix)
    application.include_router(audit_router, prefix=settings.api_prefix)
    return application


app: FastAPI = create_app()
