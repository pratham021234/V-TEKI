"""Health check endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.config import get_settings
from app.database.connection import supports_fts5
from app.schemas.api import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(session: Session = Depends(get_db_session)) -> HealthResponse:
    settings = get_settings()
    db_ok = False
    try:
        session.execute(text("SELECT 1;"))
        db_ok = True
    except Exception:
        db_ok = False

    bind = session.get_bind()
    fts_ok = supports_fts5(bind if hasattr(bind, "dispose") else None)
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        environment=settings.app_env,
        fts5_available=fts_ok,
        database_connected=db_ok,
    )
