"""Read-only Stage 8 operational analytics API endpoints (privileged roles only)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request as FastAPIRequest, status
from sqlalchemy.orm import Session

from app.core.security import get_current_employee_dev
from app.database.connection import get_db
from app.models.employee import Employee
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    ApprovalAnalyticsResponse,
    CategoryAnalyticsResponse,
    FailureAnalyticsResponse,
    IntegrationAnalyticsResponse,
    TimePeriod,
    WorkflowFunnelResponse,
)
from app.services.analytics_service import (
    AnalyticsError,
    ensure_privileged_analytics_role,
    get_approval_analytics,
    get_category_analytics,
    get_failure_analytics,
    get_integration_analytics,
    get_overview_analytics,
    get_workflow_funnel,
    resolve_time_window,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])

_FORBIDDEN_OVERRIDE_PARAMS = frozenset({"employee_id", "approver_id", "role", "actor_id"})


def _reject_override_params(http_request: FastAPIRequest) -> None:
    supplied = sorted(_FORBIDDEN_OVERRIDE_PARAMS.intersection(http_request.query_params.keys()))
    if supplied:
        raise AnalyticsError(
            f"Query parameter(s) {', '.join(supplied)} are forbidden. "
            "Identity and role are resolved strictly from the authenticated employee.",
            status_code=403,
            error_code="analytics_override_forbidden",
        )


def _require_privileged_caller(
    http_request: FastAPIRequest,
    current_employee: Employee = Depends(get_current_employee_dev),
) -> Employee:
    _reject_override_params(http_request)
    ensure_privileged_analytics_role(current_employee)
    return current_employee


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Executive operational overview derived strictly from persisted records",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Role not authorized or forbidden override parameter."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid or naive timestamp/period filter."},
    },
)
def get_overview_endpoint(
    from_dt: datetime | None = Query(default=None, alias="from", description="Inclusive UTC start timestamp (tz-aware ISO-8601)."),
    to_dt: datetime | None = Query(default=None, alias="to", description="Inclusive UTC end timestamp (tz-aware ISO-8601)."),
    period: TimePeriod | None = Query(default=None, description="Preset UTC window: 24h, 7d, 30d, 90d, all."),
    _caller: Employee = Depends(_require_privileged_caller),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewResponse:
    window = resolve_time_window(from_dt=from_dt, to_dt=to_dt, period=period)
    return get_overview_analytics(db, window=window)


@router.get(
    "/workflow-funnel",
    response_model=WorkflowFunnelResponse,
    status_code=status.HTTP_200_OK,
    summary="Current-state distribution separated from historical distinct-request audit counts",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Role not authorized or forbidden override parameter."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid or naive timestamp/period filter."},
    },
)
def get_workflow_funnel_endpoint(
    from_dt: datetime | None = Query(default=None, alias="from", description="Inclusive UTC start timestamp (tz-aware ISO-8601)."),
    to_dt: datetime | None = Query(default=None, alias="to", description="Inclusive UTC end timestamp (tz-aware ISO-8601)."),
    period: TimePeriod | None = Query(default=None, description="Preset UTC window: 24h, 7d, 30d, 90d, all."),
    _caller: Employee = Depends(_require_privileged_caller),
    db: Session = Depends(get_db),
) -> WorkflowFunnelResponse:
    window = resolve_time_window(from_dt=from_dt, to_dt=to_dt, period=period)
    return get_workflow_funnel(db, window=window)


@router.get(
    "/categories",
    response_model=CategoryAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Per-category request, approval, and simulated execution metrics",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Role not authorized or forbidden override parameter."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid or naive timestamp/period filter."},
    },
)
def get_categories_endpoint(
    from_dt: datetime | None = Query(default=None, alias="from", description="Inclusive UTC start timestamp (tz-aware ISO-8601)."),
    to_dt: datetime | None = Query(default=None, alias="to", description="Inclusive UTC end timestamp (tz-aware ISO-8601)."),
    period: TimePeriod | None = Query(default=None, description="Preset UTC window: 24h, 7d, 30d, 90d, all."),
    _caller: Employee = Depends(_require_privileged_caller),
    db: Session = Depends(get_db),
) -> CategoryAnalyticsResponse:
    window = resolve_time_window(from_dt=from_dt, to_dt=to_dt, period=period)
    return get_category_analytics(db, window=window)


@router.get(
    "/integrations",
    response_model=IntegrationAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Simulated integration adapter attempt performance metrics",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Role not authorized or forbidden override parameter."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid or naive timestamp/period filter."},
    },
)
def get_integrations_endpoint(
    from_dt: datetime | None = Query(default=None, alias="from", description="Inclusive UTC start timestamp (tz-aware ISO-8601)."),
    to_dt: datetime | None = Query(default=None, alias="to", description="Inclusive UTC end timestamp (tz-aware ISO-8601)."),
    period: TimePeriod | None = Query(default=None, description="Preset UTC window: 24h, 7d, 30d, 90d, all."),
    _caller: Employee = Depends(_require_privileged_caller),
    db: Session = Depends(get_db),
) -> IntegrationAnalyticsResponse:
    window = resolve_time_window(from_dt=from_dt, to_dt=to_dt, period=period)
    return get_integration_analytics(db, window=window)


@router.get(
    "/failures",
    response_model=FailureAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Failure, retry, recovery, and exhausted-limit analytics",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Role not authorized or forbidden override parameter."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid or naive timestamp/period filter."},
    },
)
def get_failures_endpoint(
    from_dt: datetime | None = Query(default=None, alias="from", description="Inclusive UTC start timestamp (tz-aware ISO-8601)."),
    to_dt: datetime | None = Query(default=None, alias="to", description="Inclusive UTC end timestamp (tz-aware ISO-8601)."),
    period: TimePeriod | None = Query(default=None, description="Preset UTC window: 24h, 7d, 30d, 90d, all."),
    _caller: Employee = Depends(_require_privileged_caller),
    db: Session = Depends(get_db),
) -> FailureAnalyticsResponse:
    window = resolve_time_window(from_dt=from_dt, to_dt=to_dt, period=period)
    return get_failure_analytics(db, window=window)


@router.get(
    "/approvals",
    response_model=ApprovalAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Privacy-safe aggregate approval metrics (no comments or employee PII)",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Role not authorized or forbidden override parameter."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid or naive timestamp/period filter."},
    },
)
def get_approvals_endpoint(
    from_dt: datetime | None = Query(default=None, alias="from", description="Inclusive UTC start timestamp (tz-aware ISO-8601)."),
    to_dt: datetime | None = Query(default=None, alias="to", description="Inclusive UTC end timestamp (tz-aware ISO-8601)."),
    period: TimePeriod | None = Query(default=None, description="Preset UTC window: 24h, 7d, 30d, 90d, all."),
    _caller: Employee = Depends(_require_privileged_caller),
    db: Session = Depends(get_db),
) -> ApprovalAnalyticsResponse:
    window = resolve_time_window(from_dt=from_dt, to_dt=to_dt, period=period)
    return get_approval_analytics(db, window=window)
