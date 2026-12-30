"""API endpoints for YAML policies, policy evaluation, findings, and human review."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.common import ErrorResponse
from app.schemas.governance import (
    FindingResponse,
    FindingReviewResultResponse,
    PolicyEvaluationSummaryResponse,
    PolicyRuleResponse,
    ReviewCreateRequest,
    ReviewResponse,
)
from app.services.finding_service import (
    get_finding,
    list_finding_reviews,
    list_findings,
    list_source_findings,
    submit_finding_review,
)
from app.services.policy_engine import evaluate_policies, list_policy_rules

router = APIRouter(tags=["policies & findings"])


@router.get(
    "/policies",
    response_model=list[PolicyRuleResponse],
    status_code=status.HTTP_200_OK,
    summary="List configured governance policies",
    description="Validates, syncs, and returns policy definitions loaded from data/policies.yaml.",
    responses={500: {"model": ErrorResponse, "description": "Invalid or missing policy YAML."}},
)
def list_policies_endpoint(
    db: Session = Depends(get_db),
) -> list[PolicyRuleResponse]:
    """Return configured YAML governance policy definitions."""
    return list_policy_rules(db)


@router.post(
    "/policies/evaluate",
    response_model=PolicyEvaluationSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate enabled policies across all sources",
    description=(
        "Evaluates source-level metadata policies and column-level classification "
        "policies deterministically across all registered sources. Suppresses "
        "POL-005 where POL-001 already applies and avoids duplicating active findings."
    ),
    responses={500: {"model": ErrorResponse, "description": "Policy configuration or evaluation error."}},
)
def evaluate_all_policies_endpoint(
    db: Session = Depends(get_db),
) -> PolicyEvaluationSummaryResponse:
    """Evaluate all enabled governance policies across all registered sources."""
    return evaluate_policies(db)


@router.post(
    "/sources/{source_id}/evaluate-policies",
    response_model=PolicyEvaluationSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate enabled policies for a single source",
    description="Runs deterministic YAML-driven policy evaluation against one registered data source.",
    responses={
        404: {"model": ErrorResponse, "description": "Data source not found."},
        500: {"model": ErrorResponse, "description": "Policy configuration or evaluation error."},
    },
)
def evaluate_source_policies_endpoint(
    source_id: str,
    db: Session = Depends(get_db),
) -> PolicyEvaluationSummaryResponse:
    """Evaluate enabled governance policies for one registered data source."""
    return evaluate_policies(db, source_id=source_id)


@router.get(
    "/findings",
    response_model=list[FindingResponse],
    status_code=status.HTTP_200_OK,
    summary="List governance policy findings",
    description="Lists persisted findings with optional source, policy, severity, status, and review filters.",
)
def list_findings_endpoint(
    source_id: str | None = Query(default=None),
    policy_id: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    finding_status: str | None = Query(default=None, alias="status"),
    review_status: str | None = Query(default=None),
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[FindingResponse]:
    """List persisted governance policy findings with optional filters."""
    return list_findings(
        db,
        source_id=source_id,
        policy_id=policy_id,
        severity=severity,
        status=finding_status,
        review_status=review_status,
        active_only=active_only,
    )


@router.get(
    "/findings/{finding_id}",
    response_model=FindingResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a governance finding",
    description="Returns safe evidence, status, review state, and recommendation for one finding.",
    responses={404: {"model": ErrorResponse, "description": "Finding not found."}},
)
def get_finding_endpoint(
    finding_id: str,
    db: Session = Depends(get_db),
) -> FindingResponse:
    """Retrieve one governance finding by ID."""
    return get_finding(db, finding_id)


@router.get(
    "/sources/{source_id}/findings",
    response_model=list[FindingResponse],
    status_code=status.HTTP_200_OK,
    summary="List findings for a data source",
    description="Returns governance findings associated with a registered source.",
    responses={404: {"model": ErrorResponse, "description": "Data source not found."}},
)
def list_source_findings_endpoint(
    source_id: str,
    finding_status: str | None = Query(default=None, alias="status"),
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[FindingResponse]:
    """List persisted governance findings for a single registered source."""
    return list_source_findings(
        db,
        source_id,
        status=finding_status,
        active_only=active_only,
    )


@router.post(
    "/findings/{finding_id}/review",
    response_model=FindingReviewResultResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit a human review decision",
    description=(
        "Records CONFIRMED, FALSE_POSITIVE, or NEEDS_MORE_INFORMATION against a finding, "
        "preserving original evidence and review history. Note: reviewer is a self-declared "
        "identifier for this assessment prototype (no authentication is implemented)."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Finding not found."},
        409: {"model": ErrorResponse, "description": "Invalid review status transition."},
        422: {"model": ErrorResponse, "description": "Invalid review payload."},
    },
)
def review_finding_endpoint(
    finding_id: str,
    payload: ReviewCreateRequest,
    db: Session = Depends(get_db),
) -> FindingReviewResultResponse:
    """Record a human review decision against a governance finding."""
    return submit_finding_review(db, finding_id, payload)


@router.get(
    "/findings/{finding_id}/reviews",
    response_model=list[ReviewResponse],
    status_code=status.HTTP_200_OK,
    summary="List review history for a finding",
    description="Returns chronological immutable human review records for one finding.",
    responses={404: {"model": ErrorResponse, "description": "Finding not found."}},
)
def list_finding_reviews_endpoint(
    finding_id: str,
    db: Session = Depends(get_db),
) -> list[ReviewResponse]:
    """List chronological review history for a governance finding."""
    return list_finding_reviews(db, finding_id)
