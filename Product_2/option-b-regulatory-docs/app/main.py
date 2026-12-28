"""FastAPI application entrypoint for RegIntel (Product 02).

Run locally:
    uvicorn app.main:app --reload --port 8000

DEMO IDENTITY NOTICE:
Endpoints resolve roles strictly from the persisted `users` table using the
assessment-only `X-Demo-User-Id` header. This is NOT production authentication.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.dependencies import get_db_session
from app.api.routes import audit, documents, health, obligations, questions, search, sections, users
from app.config import get_settings
from app.core.constants import DEMO_AUTH_NOTICE, AuditStatus, Role
from app.database.connection import get_engine
from app.database.init_db import init_db
from app.repositories.retrieval_repository import ensure_fts5_index
from app.services.audit_service import record_audit_event_isolated


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        engine = get_engine()
        init_db(engine)
        ensure_fts5_index(engine)
        yield

    application = FastAPI(
        title=f"{settings.app_name} API",
        version="0.7.0",
        description=(
            "Regulatory Obligation Intelligence & Grounded Question Answering Platform "
            "(Product 02 — V-TEKI). Phase 7 hardens the untrusted-document boundary, "
            "authorization, input validation, FTS5 safety, and sanitized error handling. "
            f"\n\n**Security Notice:** {DEMO_AUTH_NOTICE}"
        ),
        lifespan=lifespan,
    )

    api_prefix = "/api/v1"
    application.include_router(health.router, prefix=api_prefix)
    application.include_router(users.router, prefix=api_prefix)
    application.include_router(documents.router, prefix=api_prefix)
    application.include_router(sections.router, prefix=api_prefix)
    application.include_router(obligations.router, prefix=api_prefix)
    application.include_router(questions.router, prefix=api_prefix)
    application.include_router(search.router, prefix=api_prefix)
    application.include_router(audit.router, prefix=api_prefix)

    @application.exception_handler(RequestValidationError)
    async def sanitized_validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        # Never echo raw hostile/oversized input values, paths, or stack traces back to clients.
        sanitized_errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": str(err.get("msg", "Invalid input.")),
                "type": str(err.get("type", "validation_error")),
            }
            for err in exc.errors()
        ]
        target_engine = getattr(request.app.state, "audit_engine", None)
        if target_engine is None and get_db_session not in request.app.dependency_overrides:
            target_engine = get_engine()
        if target_engine is not None:
            record_audit_event_isolated(
                target_engine,
                action="REQUEST_VALIDATION_FAILED",
                resource=f"endpoint:{request.url.path[:100]}",
                status=AuditStatus.DENIED,
                role=Role.VIEWER.value,
                user_id=None,
                details={
                    "error_count": len(sanitized_errors),
                    "error_types": sorted({e["type"] for e in sanitized_errors}),
                },
            )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": sanitized_errors},
        )

    @application.exception_handler(Exception)
    async def sanitized_unhandled_exception_handler(
        _request: Request,
        _exc: Exception,
    ) -> JSONResponse:
        # Never expose stack traces, SQL queries, or restricted content to clients.
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal error occurred."},
        )

    return application


app = create_app()
