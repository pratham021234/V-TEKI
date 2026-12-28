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
from fastapi.responses import JSONResponse

from app.api.routes import audit, documents, health, obligations, questions, search, sections, users
from app.config import get_settings
from app.core.constants import DEMO_AUTH_NOTICE
from app.database.connection import get_engine
from app.database.init_db import init_db
from app.repositories.retrieval_repository import ensure_fts5_index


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
        version="0.5.0",
        description=(
            "Regulatory Obligation Intelligence & Grounded Question Answering Platform "
            "(Product 02 — V-TEKI). Phase 5 provides centralized backend role-based "
            "authorization and SQL-filtered secure retrieval. "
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
