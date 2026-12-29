"""Read-only Stage 5 endpoints for an employee's pending approval queue and history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request as FastAPIRequest, status
from sqlalchemy.orm import Session

from app.core.security import get_current_employee_dev
from app.database.connection import get_db
from app.models.employee import Employee
from app.schemas.approval import (
    ApprovalHistoryResponse,
    PendingApprovalQueueResponse,
)
from app.services.approval_service import (
    ApprovalError,
    list_my_approval_history,
    list_my_pending_approvals,
)

router = APIRouter(prefix="/approvals", tags=["approvals"])

_FORBIDDEN_OVERRIDE_PARAMS = frozenset({"employee_id", "approver_id", "role"})


def _reject_identity_override_params(http_request: FastAPIRequest) -> None:
    supplied = sorted(_FORBIDDEN_OVERRIDE_PARAMS.intersection(http_request.query_params.keys()))
    if supplied:
        raise ApprovalError(
            f"Query parameter(s) {', '.join(supplied)} are forbidden. "
            "Approval queues and history are strictly scoped to the authenticated employee.",
            status_code=403,
            error_code="queue_override_forbidden",
        )


@router.get(
    "/my-pending",
    response_model=PendingApprovalQueueResponse,
    status_code=status.HTTP_200_OK,
    summary="List pending approvals assigned strictly to the current employee",
    description=(
        "Uses the development `X-Employee-Id` identity header to return ONLY "
        "pending approvals assigned to the caller, ordered oldest-assigned first. "
        "Callers cannot specify another employee's ID."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Inactive employee or forbidden identity override param."},
    },
)
def get_my_pending_approvals_endpoint(
    http_request: FastAPIRequest,
    page: int = Query(default=1, ge=1, description="1-based page number."),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page (max 100)."),
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> PendingApprovalQueueResponse:
    _reject_identity_override_params(http_request)
    return list_my_pending_approvals(
        db,
        current_employee=current_employee,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/my-history",
    response_model=ApprovalHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="List past approval and rejection decisions made strictly by the current employee",
    description=(
        "Uses the development `X-Employee-Id` identity header to return ONLY "
        "decisions made by the caller. Callers cannot access other approvers' history."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Inactive employee or forbidden identity override param."},
    },
)
def get_my_approval_history_endpoint(
    http_request: FastAPIRequest,
    page: int = Query(default=1, ge=1, description="1-based page number."),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page (max 100)."),
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> ApprovalHistoryResponse:
    _reject_identity_override_params(http_request)
    return list_my_approval_history(
        db,
        current_employee=current_employee,
        page=page,
        page_size=page_size,
    )
