"""API endpoints for governance remediation tracking (never modifies source CSVs)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.common import ErrorResponse
from app.schemas.governance import (
    RemediationCreateRequest,
    RemediationResponse,
    RemediationUpdateRequest,
)
from app.services.remediation_service import (
    create_remediation,
    get_remediation,
    list_remediations,
    update_remediation,
)

router = APIRouter(tags=["remediations"])


@router.post(
    "/findings/{finding_id}/remediations",
    response_model=RemediationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a remediation action for a finding",
    description="Creates a governance remediation work item. Does not alter source CSV files.",
    responses={
        404: {"model": ErrorResponse, "description": "Finding not found."},
        409: {"model": ErrorResponse, "description": "Cannot remediate a dismissed FALSE_POSITIVE finding."},
        422: {"model": ErrorResponse, "description": "Invalid remediation payload."},
    },
)
def create_remediation_endpoint(
    finding_id: str,
    payload: RemediationCreateRequest,
    db: Session = Depends(get_db),
) -> RemediationResponse:
    """Create a governance remediation task for a finding."""
    return create_remediation(db, finding_id, payload)


@router.get(
    "/findings/{finding_id}/remediations",
    response_model=list[RemediationResponse],
    status_code=status.HTTP_200_OK,
    summary="List remediation actions for a finding",
    description="Returns remediation work items attached to the specified finding.",
    responses={404: {"model": ErrorResponse, "description": "Finding not found."}},
)
def list_finding_remediations_endpoint(
    finding_id: str,
    db: Session = Depends(get_db),
) -> list[RemediationResponse]:
    """List remediation actions attached to a specific finding."""
    return list_remediations(db, finding_id=finding_id)


@router.get(
    "/remediations",
    response_model=list[RemediationResponse],
    status_code=status.HTTP_200_OK,
    summary="List all remediation actions",
    description="Lists remediation work items across all findings with optional status filter.",
)
def list_remediations_endpoint(
    remediation_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[RemediationResponse]:
    """List all remediation actions across findings."""
    return list_remediations(db, status=remediation_status)


@router.get(
    "/remediations/{remediation_id}",
    response_model=RemediationResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a remediation action",
    description="Returns status, owner, priority, due date, and completion notes for one remediation.",
    responses={404: {"model": ErrorResponse, "description": "Remediation not found."}},
)
def get_remediation_endpoint(
    remediation_id: str,
    db: Session = Depends(get_db),
) -> RemediationResponse:
    """Retrieve one remediation action by ID."""
    return get_remediation(db, remediation_id)


@router.patch(
    "/remediations/{remediation_id}",
    response_model=RemediationResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a remediation action",
    description=(
        "Updates remediation status, assignment, priority, due date, or completion notes. "
        "Marking COMPLETED requires non-empty completion_notes."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Remediation not found."},
        409: {"model": ErrorResponse, "description": "Invalid remediation status transition."},
        422: {"model": ErrorResponse, "description": "Missing completion_notes or invalid payload."},
    },
)
def update_remediation_endpoint(
    remediation_id: str,
    payload: RemediationUpdateRequest,
    db: Session = Depends(get_db),
) -> RemediationResponse:
    """Update a remediation action with status-transition validation."""
    return update_remediation(db, remediation_id, payload)
