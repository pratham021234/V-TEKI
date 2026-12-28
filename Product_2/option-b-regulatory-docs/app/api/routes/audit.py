"""Authorized audit-history endpoints (append-only, sanitized metadata only)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, get_db_session
from app.schemas.api import AuditEventResponse, AuditLogListResponse
from app.services.audit_service import (
    get_authorized_audit_event,
    list_authorized_audit_events,
)
from app.services.authorization_service import AuthorizationContext

router = APIRouter(prefix="/audit-logs", tags=["audit"])


def _to_response(entry) -> AuditEventResponse:
    details = {}
    if entry.details_json:
        try:
            details = json.loads(entry.details_json)
        except (ValueError, TypeError):
            details = {}
    return AuditEventResponse(
        event_id=entry.event_id,
        user_id=entry.user_id,
        role=entry.role,
        action=entry.action,
        resource=entry.resource,
        status=entry.status,
        details=details,
        created_at=entry.created_at,
    )


@router.get("", response_model=AuditLogListResponse)
def list_audit_logs(
    action: str | None = Query(default=None),
    event_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> AuditLogListResponse:
    """List audit events visible to the resolved identity (no sensitive content)."""
    entries, total = list_authorized_audit_events(
        session,
        user_id=ctx.user_id,
        role=ctx.role.value,
        allowed_levels=ctx.allowed_level_values,
        action=action,
        status=event_status,
        limit=limit,
        offset=offset,
    )
    return AuditLogListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[_to_response(evt) for evt in entries],
    )


@router.get("/{event_id}", response_model=AuditEventResponse)
def get_audit_log(
    event_id: str,
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> AuditEventResponse:
    """Fetch a single audit event only if visible to the resolved identity."""
    entry = get_authorized_audit_event(
        session,
        event_id,
        user_id=ctx.user_id,
        role=ctx.role.value,
        allowed_levels=ctx.allowed_level_values,
    )
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Audit event not found or not accessible.",
        )
    return _to_response(entry)
