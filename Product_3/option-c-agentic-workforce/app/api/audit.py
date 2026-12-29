"""Read-only Stage 8 audit event search and request/execution timeline endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request as FastAPIRequest, status
from sqlalchemy.orm import Session

from app.core.security import get_current_employee_dev
from app.database.connection import get_db
from app.models.employee import Employee
from app.schemas.analytics import (
    AuditEventListResponse,
    ExecutionTimelineResponse,
    RequestTimelineResponse,
    TimePeriod,
)
from app.services.analytics_service import (
    AnalyticsError,
    resolve_time_window,
)
from app.services.audit_query_service import (
    get_execution_timeline,
    get_request_timeline,
    search_audit_events,
)

router = APIRouter(prefix="/audit", tags=["audit"])

_SEARCH_FORBIDDEN_PARAMS = frozenset({"employee_id", "approver_id", "role"})
_TIMELINE_FORBIDDEN_PARAMS = frozenset({"employee_id", "approver_id", "role", "actor_id"})


def _reject_params(http_request: FastAPIRequest, forbidden: frozenset[str]) -> None:
    supplied = sorted(forbidden.intersection(http_request.query_params.keys()))
    if supplied:
        raise AnalyticsError(
            f"Query parameter(s) {', '.join(supplied)} are forbidden. "
            "Identity and role are resolved strictly from the authenticated employee.",
            status_code=403,
            error_code="audit_override_forbidden",
        )


@router.get(
    "/events",
    response_model=AuditEventListResponse,
    status_code=status.HTTP_200_OK,
    summary="Paginated read-only audit event search (privileged roles only)",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Role not authorized or forbidden override parameter."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid filter, pagination, or timestamp."},
    },
)
def search_audit_events_endpoint(
    http_request: FastAPIRequest,
    request_id: str | None = Query(default=None, description="Filter by human-readable or UUID request ID."),
    action: str | None = Query(default=None, description="Filter by exact audit action name."),
    actor_id: str | None = Query(default=None, description="Filter by recorded actor_id."),
    category: str | None = Query(default=None, description="Filter by request category."),
    outcome: Literal["success", "failure", "info"] | None = Query(default=None, description="Filter by derived outcome."),
    from_dt: datetime | None = Query(default=None, alias="from", description="Inclusive UTC start timestamp (tz-aware ISO-8601)."),
    to_dt: datetime | None = Query(default=None, alias="to", description="Inclusive UTC end timestamp (tz-aware ISO-8601)."),
    period: TimePeriod | None = Query(default=None, description="Preset UTC window: 24h, 7d, 30d, 90d, all."),
    sort: Literal["asc", "desc"] = Query(default="desc", description="Chronological sort order (asc or desc)."),
    page: int = Query(default=1, ge=1, description="1-based page number."),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page (max 100)."),
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> AuditEventListResponse:
    _reject_params(http_request, _SEARCH_FORBIDDEN_PARAMS)
    window = resolve_time_window(from_dt=from_dt, to_dt=to_dt, period=period)
    return search_audit_events(
        db,
        current_employee=current_employee,
        window=window,
        request_id=request_id,
        action=action,
        actor_id=actor_id,
        category=category,
        outcome=outcome,
        sort_order=sort,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/requests/{request_id}/timeline",
    response_model=RequestTimelineResponse,
    status_code=status.HTTP_200_OK,
    summary="Chronological audit timeline for a request (requester or assigned approver only)",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Caller is neither the requester nor the assigned approver."},
        status.HTTP_404_NOT_FOUND: {"description": "Request not found."},
    },
)
def get_request_timeline_endpoint(
    request_id: str,
    http_request: FastAPIRequest,
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> RequestTimelineResponse:
    _reject_params(http_request, _TIMELINE_FORBIDDEN_PARAMS)
    return get_request_timeline(
        db,
        request_identifier=request_id,
        current_employee=current_employee,
    )


@router.get(
    "/executions/{execution_id}/timeline",
    response_model=ExecutionTimelineResponse,
    status_code=status.HTTP_200_OK,
    summary="Chronological execution attempt and audit timeline",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Caller is not requester, assigned approver, or privileged role."},
        status.HTTP_404_NOT_FOUND: {"description": "Execution not found."},
    },
)
def get_execution_timeline_endpoint(
    execution_id: str,
    http_request: FastAPIRequest,
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> ExecutionTimelineResponse:
    _reject_params(http_request, _TIMELINE_FORBIDDEN_PARAMS)
    return get_execution_timeline(
        db,
        execution_id=execution_id,
        current_employee=current_employee,
    )
