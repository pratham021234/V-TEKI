"""Read-only API endpoint for querying append-only governance audit history."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import AuditLog
from app.schemas.audit import AuditLogResponse

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get(
    "",
    response_model=list[AuditLogResponse],
    status_code=status.HTTP_200_OK,
    summary="List read-only governance audit events",
    description=(
        "Returns chronological append-only audit trail events with optional filters. "
        "Events are read-only and never contain raw sensitive dataset values."
    ),
)
def list_audit_logs_endpoint(
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    source_id: str | None = Query(default=None),
    finding_id: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AuditLogResponse]:
    """List append-only audit trail entries ordered newest first."""
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip().upper())
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type.strip().lower())
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id.strip())
    if source_id:
        stmt = stmt.where(AuditLog.source_id == source_id.strip())
    if finding_id:
        stmt = stmt.where(AuditLog.finding_id == finding_id.strip())
    if date_from is not None:
        stmt = stmt.where(AuditLog.timestamp >= date_from)
    if date_to is not None:
        stmt = stmt.where(AuditLog.timestamp <= date_to)

    stmt = stmt.order_by(AuditLog.timestamp.desc()).limit(limit)
    rows = db.scalars(stmt).all()
    return [AuditLogResponse.model_validate(row) for row in rows]
