"""Controlled Stage 7 API endpoints for execution orchestration, retry, and status."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from app.core.security import get_current_employee_dev
from app.database.connection import get_db
from app.models.employee import Employee
from app.schemas.execution import (
    ExecuteRequestPayload,
    ExecutionResponse,
    RetryRequestPayload,
)
from app.services.execution_service import (
    execute_request,
    get_execution_by_id,
    get_execution_for_request_api,
    retry_execution,
    to_execution_response,
)

router = APIRouter(tags=["executions"])


@router.post(
    "/requests/{request_id}/execute",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute an explicitly APPROVED request through its mock integration adapter",
    description=(
        "Independently verifies persisted `APPROVED` state, active non-self "
        "assigned approver identity (via development `X-Employee-Id` header), "
        "policy version, and complete extracted fields before claiming a durable "
        "idempotency record and invoking the registered mock adapter.\n\n"
        "Extra fields (such as `approved`, `approver_id`, `adapter`, or "
        "`failure_mode`) are forbidden (HTTP 422)."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Caller is not the assigned approver or inactive."},
        status.HTTP_404_NOT_FOUND: {"description": "Request ID not found."},
        status.HTTP_409_CONFLICT: {"description": "Request ineligible, cross-request key reuse, or recovery required."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Incomplete extraction data or forbidden payload fields."},
    },
)
def execute_request_endpoint(
    request_id: str,
    payload: ExecuteRequestPayload | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> ExecutionResponse:
    outcome = execute_request(
        db,
        request_id,
        actor_employee_id=current_employee.employee_id,
        idempotency_key=idempotency_key,
        note=payload.note if payload else None,
    )
    return to_execution_response(outcome)


@router.post(
    "/requests/{request_id}/retry",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Safely retry a FAILED execution within configured max attempts",
    description=(
        "Reuses the original logical idempotency key, preserves all prior failed "
        "attempts, enforces `execution_max_attempts` (default: 3), and never "
        "creates or modifies approval records. Restricted to the exact assigned "
        "approver via `X-Employee-Id`."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Caller is not the assigned approver."},
        status.HTTP_404_NOT_FOUND: {"description": "Request ID not found."},
        status.HTTP_409_CONFLICT: {"description": "Request not FAILED, max attempts exceeded, or recovery required."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Forbidden extra payload fields."},
    },
)
def retry_execution_endpoint(
    request_id: str,
    payload: RetryRequestPayload | None = None,
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> ExecutionResponse:
    outcome = retry_execution(
        db,
        request_id,
        actor_employee_id=current_employee.employee_id,
        reason=payload.reason if payload else None,
    )
    return to_execution_response(outcome)


@router.get(
    "/requests/{request_id}/execution",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve execution details for a request (requester or assigned approver only)",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Caller is neither the requester nor the assigned approver."},
        status.HTTP_404_NOT_FOUND: {"description": "Request or execution not found."},
    },
)
def get_request_execution_endpoint(
    request_id: str,
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> ExecutionResponse:
    outcome = get_execution_for_request_api(
        db,
        request_id,
        actor_employee_id=current_employee.employee_id,
    )
    return to_execution_response(outcome)


@router.get(
    "/executions/{execution_id}",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve execution details by execution ID (requester or assigned approver only)",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Caller is neither the requester nor the assigned approver."},
        status.HTTP_404_NOT_FOUND: {"description": "Execution ID not found."},
    },
)
def get_execution_endpoint(
    execution_id: str,
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> ExecutionResponse:
    outcome = get_execution_by_id(
        db,
        execution_id,
        actor_employee_id=current_employee.employee_id,
    )
    return to_execution_response(outcome)
