"""Authorized obligation listing and detail endpoints (reuses Phase 4 registry)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, get_db_session
from app.core.constants import AuditStatus, ConfidenceLevel, DeadlineKind, Role
from app.core.exceptions import (
    InvalidReviewActionError,
    ObligationNotFoundError,
    SourceIntegrityError,
)
from app.core.injection_guard import contains_disallowed_control_chars
from app.schemas.obligation_registry import (
    ObligationListResponse,
    ObligationQueryFilters,
    ObligationRecord,
    ObligationSortField,
    ReviewActionRequest,
    ReviewActionResult,
)
from app.services.audit_service import record_audit_event_isolated
from app.services.authorization_service import AuthorizationContext
from app.services.document_access_service import (
    ResourceNotAccessibleError,
    get_obligation_for_user,
    list_obligations_for_user,
)
from app.services.obligation_review_service import apply_review_action

router = APIRouter(prefix="/obligations", tags=["obligations"])


@router.get("", response_model=ObligationListResponse)
def list_obligations(
    document_id: str | None = Query(default=None),
    section_ref: str | None = Query(default=None),
    obligation_type: Literal["requirement", "prohibition"] | None = Query(default=None),
    review_status: Literal["pending", "approved", "rejected", "needs_clarification"] | None = Query(
        default=None
    ),
    confidence_level: ConfidenceLevel | None = Query(default=None),
    review_required: bool | None = Query(default=None),
    has_deadline: bool | None = Query(default=None),
    deadline_type: DeadlineKind | None = Query(default=None),
    access_level: str | None = Query(default=None),
    sort_by: ObligationSortField = Query(default="obligation_id"),
    sort_order: Literal["asc", "desc"] = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> ObligationListResponse:
    """List authorized mandatory obligations using SQL-level access filtering."""
    filters = ObligationQueryFilters(
        document_id=document_id,
        section_ref=section_ref,
        obligation_type=obligation_type,
        review_status=review_status,
        confidence_level=confidence_level,
        review_required=review_required,
        has_deadline=has_deadline,
        deadline_type=deadline_type,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )
    return list_obligations_for_user(
        session,
        ctx,
        filters,
        requested_access_level=access_level,
    )


@router.get("/{obligation_id}", response_model=ObligationRecord)
def get_obligation(
    obligation_id: str,
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> ObligationRecord:
    """Retrieve a single authorized obligation after parent-document access and integrity checks."""
    try:
        return get_obligation_for_user(session, ctx, obligation_id)
    except ResourceNotAccessibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SourceIntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Obligation source integrity check failed.",
        ) from exc


@router.post("/{obligation_id}/review", response_model=ReviewActionResult)
def review_obligation(
    obligation_id: str,
    payload: ReviewActionRequest,
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> ReviewActionResult:
    """Apply approve/reject/needs_clarification review decision via existing Phase 4 service.

    Enforces parent-document access BEFORE exposing or mutating the obligation.
    Reviewer identity is always resolved from the backend `AuthorizationContext`.
    """
    if payload.note and contains_disallowed_control_chars(payload.note):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Review note contains disallowed control characters.",
        )

    # Authorize parent document access first (non-disclosing 404 if denied or missing).
    try:
        get_obligation_for_user(session, ctx, obligation_id)
    except ResourceNotAccessibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SourceIntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Obligation source integrity check failed.",
        ) from exc

    bind = session.get_bind()
    engine = bind if hasattr(bind, "dispose") else None

    if ctx.role == Role.VIEWER:
        record_audit_event_isolated(
            engine,
            action="OBLIGATION_REVIEW_REJECTED",
            resource=f"obligation:{obligation_id}",
            status=AuditStatus.DENIED,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={
                "obligation_id": obligation_id,
                "attempted_status": payload.status,
                "reason": "viewer_role_read_only",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewer role is read-only and cannot submit obligation review decisions.",
        )

    try:
        return apply_review_action(
            obligation_id=obligation_id,
            status=payload.status,
            reviewer_user_id=ctx.user_id,
            note=payload.note,
            engine=engine,
        )
    except ObligationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Obligation not found or not accessible.",
        ) from exc
    except InvalidReviewActionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SourceIntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Obligation source integrity check failed.",
        ) from exc
