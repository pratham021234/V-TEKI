"""Real application health endpoint backed by database connectivity checks."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.database.connection import check_database_connection, engine
from app.schemas.common import DatabaseHealth, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> JSONResponse:
    """Return service status and live SQLite connectivity/foreign-key status."""
    settings = get_settings()
    connected, error_message, tables_count, fk_enabled = check_database_connection(engine)

    payload = HealthResponse(
        status="ok" if connected else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(timezone.utc).isoformat(),
        database=DatabaseHealth(
            connected=connected,
            dialect=engine.dialect.name,
            tables_count=tables_count,
            foreign_keys_enabled=fk_enabled,
            error=error_message,
        ),
    )
    http_status = status.HTTP_200_OK if connected else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=http_status, content=payload.model_dump())
