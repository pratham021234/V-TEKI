"""FastAPI application entrypoint with versioned /api/v1 router and sanitized error handling."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.routes import analytics, auth, customers, features, health, ingestion, investigations, risk
from app.config import get_settings
from app.core.exceptions import RiskRadarError
from app.core.logging import configure_logging, get_logger
from app.database.init_db import init_database

logger = get_logger("main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    init_database(seed_users=True)
    logger.info("RiskRadar API v%s started (env=%s)", __version__, settings.app_env)
    yield
    logger.info("RiskRadar API shutting down")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="RiskRadar API",
        version=__version__,
        description=(
            "Explainable Fraud Risk Investigation & Prioritization Platform — "
            "Option A of the V-TEKI Enterprise Intelligence Assessment.\n\n"
            "All risk scores are deterministic investigation prioritization indices (0-100), "
            "NOT fraud probabilities. Post-period reviewed outcomes are strictly excluded "
            "from historical features and scores."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(RiskRadarError)
    async def riskradar_error_handler(_request: Request, exc: RiskRadarError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.error_code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        sanitized = [
            {"loc": list(err.get("loc", ())), "msg": err.get("msg", "Invalid input"), "type": err.get("type", "")}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "request_validation_error",
                    "message": "Request payload failed schema validation.",
                    "details": sanitized,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_server_error",
                    "message": "An unexpected server error occurred. No sensitive details were exposed.",
                    "details": None,
                }
            },
        )

    prefix = "/api/v1"
    app.include_router(health.router, prefix=prefix)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(ingestion.router, prefix=prefix)
    app.include_router(customers.router, prefix=prefix)
    app.include_router(features.router, prefix=prefix)
    app.include_router(risk.router, prefix=prefix)
    app.include_router(investigations.router, prefix=prefix)
    app.include_router(analytics.router, prefix=prefix)

    @app.get("/", tags=["Root"])
    def root() -> dict[str, str]:
        return {
            "service": settings.app_name,
            "version": __version__,
            "docs": "/docs",
            "health": f"{prefix}/health",
        }

    return app


app = create_app()
