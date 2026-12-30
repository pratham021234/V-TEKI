"""WorkFlowGuard FastAPI application foundation (Stage 1)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request as FastAPIRequest, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import api_router
from app.core.config import configure_logging, get_settings
from app.core.security import SecurityError
from app.database.connection import check_database_connection, engine
from app.database.init_db import init_database
from app.schemas import DatabaseHealth, ErrorResponse, HealthResponse
from app.services.analytics_service import AnalyticsError
from app.services.approval_router import RoutingError
from app.services.approval_service import ApprovalError
from app.services.execution_service import ExecutionError
from app.services.intake import IntakeError
from app.services.policy_engine import PolicyConfigurationError
from app.services.request_processor import RequestProcessorError

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize logging/schema on startup and dispose DB connections on shutdown."""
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
        logger.info("Startup database initialization verified %d tables.", len(tables))
    except Exception:
        logger.exception(
            "Database initialization failed during startup; /health will report degraded status."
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
    """Create and configure the WorkFlowGuard FastAPI application instance."""
    application = FastAPI(
        title=settings.app_name,
        description=(
            "AI-assisted enterprise operations workflow system. "
            "Stages 1-8 provide persistent workflow state, SQLite/SQLAlchemy 2.x "
            "database architecture, synthetic policy configuration, role-based "
            "security helpers, request intake with idempotency protection, "
            "deterministic classification, structured extraction, IDR monetary "
            "normalization, deterministic policy routing, human approval/rejection, "
            "mock enterprise integration adapters, execution orchestration with "
            "durable idempotency/retries/recovery, append-only audit logging, "
            "and read-only operational analytics/audit timelines. AI must never "
            "independently approve or execute consequential requests."
        ),
        version=settings.app_version,
        lifespan=lifespan,
    )

    @application.exception_handler(SecurityError)
    async def handle_security_error(_request: FastAPIRequest, exc: SecurityError) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error=exc.error_code,
            detail=exc.message,
        )

    @application.exception_handler(IntakeError)
    async def handle_intake_error(_request: FastAPIRequest, exc: IntakeError) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error=exc.error_code,
            detail=exc.message,
        )

    @application.exception_handler(RequestProcessorError)
    async def handle_processor_error(
        _request: FastAPIRequest,
        exc: RequestProcessorError,
    ) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error=exc.error_code,
            detail=exc.message,
        )

    @application.exception_handler(RoutingError)
    async def handle_routing_error(
        _request: FastAPIRequest,
        exc: RoutingError,
    ) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error=exc.error_code,
            detail=exc.message,
        )

    @application.exception_handler(ApprovalError)
    async def handle_approval_error(
        _request: FastAPIRequest,
        exc: ApprovalError,
    ) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error=exc.error_code,
            detail=exc.message,
        )

    @application.exception_handler(ExecutionError)
    async def handle_execution_error(
        _request: FastAPIRequest,
        exc: ExecutionError,
    ) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error=exc.error_code,
            detail=exc.message,
        )

    @application.exception_handler(AnalyticsError)
    async def handle_analytics_error(
        _request: FastAPIRequest,
        exc: AnalyticsError,
    ) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error=exc.error_code,
            detail=exc.message,
        )

    @application.exception_handler(PolicyConfigurationError)
    async def handle_policy_config_error(
        _request: FastAPIRequest,
        _exc: PolicyConfigurationError,
    ) -> JSONResponse:
        logger.exception("Invalid approval policy configuration.")
        return _error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error="policy_configuration_error",
            detail="Approval policy configuration is invalid. Routing halted safely.",
        )

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: FastAPIRequest,
        exc: RequestValidationError,
    ) -> JSONResponse:
        # Omit raw input values so untrusted or sensitive payloads are not echoed in 422 responses.
        sanitized_errors = [
            {
                "loc": list(err.get("loc", ())),
                "msg": str(err.get("msg", "Invalid input.")),
                "type": str(err.get("type", "validation_error")),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error="validation_error",
            detail="Request payload validation failed.",
            metadata={"errors": jsonable_encoder(sanitized_errors)},
        )

    @application.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: FastAPIRequest,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            error="http_error",
            detail=str(exc.detail),
        )

    @application.exception_handler(SQLAlchemyError)
    async def handle_database_error(
        _request: FastAPIRequest,
        _exc: SQLAlchemyError,
    ) -> JSONResponse:
        logger.exception("Unhandled database error.")
        return _error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error="database_error",
            detail="A database error occurred while processing the request.",
        )

    @application.exception_handler(Exception)
    async def handle_unexpected_error(
        _request: FastAPIRequest,
        _exc: Exception,
    ) -> JSONResponse:
        logger.exception("Unhandled internal server error.")
        return _error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error="internal_server_error",
            detail="An unexpected internal error occurred.",
        )

    @application.get(
        "/health",
        response_model=HealthResponse,
        tags=["system"],
        summary="Check application availability and database connectivity",
        responses={
            status.HTTP_503_SERVICE_UNAVAILABLE: {
                "model": HealthResponse,
                "description": "Application is running, but the database is unavailable.",
            }
        },
    )
    def health_check() -> JSONResponse:
        connected, error_message, tables_count = check_database_connection(engine)
        payload = HealthResponse(
            application=settings.app_name,
            application_status="up",
            status="ok" if connected else "degraded",
            environment=settings.environment,
            version=settings.app_version,
            timestamp=datetime.now(timezone.utc),
            database=DatabaseHealth(
                connected=connected,
                dialect=engine.dialect.name,
                tables_count=tables_count,
                error=error_message,
            ),
        )
        http_status = status.HTTP_200_OK if connected else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(status_code=http_status, content=payload.model_dump(mode="json"))

    application.include_router(api_router, prefix=settings.api_prefix)
    return application


app: FastAPI = create_app()
