"""Finding persistence queries, serialization, and human review workflow service."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import DataSentinelError
from app.models import AuditLog, PolicyFinding, Review
from app.schemas.governance import (
    FindingResponse,
    FindingReviewResultResponse,
    FindingStatus,
    ReviewCreateRequest,
    ReviewDecision,
    ReviewResponse,
)
from app.services.source_registry import get_source

logger = logging.getLogger(__name__)

# Allowed transitions keyed by current finding status -> set of valid ReviewDecisions.
_ALLOWED_REVIEW_TRANSITIONS: dict[str, frozenset[ReviewDecision]] = {
    FindingStatus.OPEN.value: frozenset(
        {
            ReviewDecision.CONFIRMED,
            ReviewDecision.FALSE_POSITIVE,
            ReviewDecision.NEEDS_MORE_INFORMATION,
        }
    ),
    FindingStatus.CONFIRMED.value: frozenset(
        {
            ReviewDecision.FALSE_POSITIVE,
            ReviewDecision.NEEDS_MORE_INFORMATION,
        }
    ),
    FindingStatus.FALSE_POSITIVE.value: frozenset(),
    FindingStatus.RESOLVED.value: frozenset(),
}


def get_review_status(finding: PolicyFinding) -> str:
    """Read normalized review_status from safe finding evidence."""
    ev = finding.evidence_summary if isinstance(finding.evidence_summary, dict) else {}
    return str(ev.get("review_status", "PENDING_REVIEW"))


def to_finding_response(finding: PolicyFinding) -> FindingResponse:
    """Serialize a persisted ``PolicyFinding`` into a safe public response."""
    ev = dict(finding.evidence_summary) if isinstance(finding.evidence_summary, dict) else {}
    return FindingResponse(
        finding_id=finding.finding_id,
        policy_id=finding.policy_id,
        source_id=finding.source_id,
        column_id=finding.column_id,
        classification_id=finding.classification_id,
        scan_id=finding.scan_id,
        column_scope=finding.column_scope,
        severity=finding.severity,
        title=finding.title,
        description=finding.description,
        recommendation=finding.recommendation,
        status=finding.status,
        review_status=str(ev.get("review_status", "PENDING_REVIEW")),
        is_active=bool(finding.is_active),
        evidence_summary=ev,
        created_at=finding.created_at,
        updated_at=finding.updated_at,
    )


def get_finding_model(db: Session, finding_id: str) -> PolicyFinding:
    """Retrieve a ``PolicyFinding`` ORM instance or raise 404."""
    finding = db.get(PolicyFinding, finding_id)
    if finding is None:
        raise DataSentinelError(
            f"Finding '{finding_id}' was not found.",
            status_code=404,
            error_code="finding_not_found",
        )
    return finding


def get_finding(db: Session, finding_id: str) -> FindingResponse:
    """Retrieve a single finding response by ID or raise 404."""
    return to_finding_response(get_finding_model(db, finding_id))


def list_findings(
    db: Session,
    *,
    source_id: str | None = None,
    policy_id: str | None = None,
    severity: str | None = None,
    status: str | None = None,
    review_status: str | None = None,
    active_only: bool = False,
) -> list[FindingResponse]:
    """List persisted governance findings with optional structured filters."""
    stmt = select(PolicyFinding)
    if source_id:
        stmt = stmt.where(PolicyFinding.source_id == source_id)
    if policy_id:
        stmt = stmt.where(PolicyFinding.policy_id == policy_id.upper())
    if severity:
        stmt = stmt.where(PolicyFinding.severity == severity.lower())
    if status:
        stmt = stmt.where(PolicyFinding.status == status.upper())
    if active_only:
        stmt = stmt.where(PolicyFinding.is_active.is_(True))

    stmt = stmt.order_by(
        PolicyFinding.is_active.desc(),
        PolicyFinding.source_id.asc(),
        PolicyFinding.policy_id.asc(),
        PolicyFinding.column_scope.asc(),
    )
    rows = db.scalars(stmt).all()

    results = [to_finding_response(row) for row in rows]
    if review_status:
        target_rs = review_status.upper()
        results = [item for item in results if item.review_status.upper() == target_rs]
    return results


def list_source_findings(
    db: Session,
    source_id: str,
    *,
    status: str | None = None,
    active_only: bool = False,
) -> list[FindingResponse]:
    """List persisted findings belonging to one verified data source."""
    get_source(db, source_id)
    return list_findings(
        db,
        source_id=source_id,
        status=status,
        active_only=active_only,
    )


def submit_finding_review(
    db: Session,
    finding_id: str,
    payload: ReviewCreateRequest,
) -> FindingReviewResultResponse:
    """Record a human review decision while preserving automated evidence and history.

    Note: ``payload.reviewer`` is a self-declared identifier for this assessment
    prototype; no user authentication is performed.
    """
    finding = get_finding_model(db, finding_id)
    allowed = _ALLOWED_REVIEW_TRANSITIONS.get(finding.status, frozenset())
    if payload.decision not in allowed:
        raise DataSentinelError(
            f"Invalid review transition from status '{finding.status}' "
            f"with decision '{payload.decision.value}'.",
            status_code=409,
            error_code="invalid_review_transition",
        )

    previous_status = finding.status
    ev = dict(finding.evidence_summary) if isinstance(finding.evidence_summary, dict) else {}

    if payload.decision == ReviewDecision.CONFIRMED:
        new_status = FindingStatus.CONFIRMED.value
        finding.is_active = True
        ev["review_status"] = "CONFIRMED"
    elif payload.decision == ReviewDecision.FALSE_POSITIVE:
        new_status = FindingStatus.FALSE_POSITIVE.value
        finding.is_active = False
        ev["review_status"] = "FALSE_POSITIVE"
    else:
        # NEEDS_MORE_INFORMATION keeps the finding open for further assessment.
        new_status = FindingStatus.OPEN.value
        finding.is_active = True
        ev["review_status"] = "NEEDS_MORE_INFORMATION"

    if payload.reason is not None:
        ev["latest_review_reason"] = payload.reason
    ev["reviewer_identity_note"] = "Self-declared identifier (no authentication in prototype)."

    finding.status = new_status
    finding.evidence_summary = ev

    review_comment = payload.comment
    if payload.reason and review_comment:
        stored_comment = f"{payload.reason} — {review_comment}"
    else:
        stored_comment = review_comment or payload.reason

    review = Review(
        review_id=f"REV-{uuid.uuid4().hex[:12].upper()}",
        finding_id=finding.finding_id,
        reviewer=payload.reviewer,
        decision=payload.decision.value,
        previous_status=previous_status,
        new_status=new_status,
        comment=stored_comment,
    )
    db.add(review)
    db.flush()

    db.add(
        AuditLog(
            event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            source_id=finding.source_id,
            finding_id=finding.finding_id,
            actor=payload.reviewer,
            action="FINDING_REVIEWED",
            entity_type="policy_finding",
            entity_id=finding.finding_id,
            previous_status=previous_status,
            new_status=new_status,
            details={
                "review_id": review.review_id,
                "policy_id": finding.policy_id,
                "decision": payload.decision.value,
                "column_scope": finding.column_scope,
            },
        )
    )
    db.commit()
    db.refresh(finding)
    db.refresh(review)

    logger.info(
        "Recorded review %s (%s) on finding %s (%s -> %s).",
        review.review_id,
        payload.decision.value,
        finding.finding_id,
        previous_status,
        new_status,
    )
    return FindingReviewResultResponse(
        review=ReviewResponse.model_validate(review),
        finding=to_finding_response(finding),
    )


def list_finding_reviews(db: Session, finding_id: str) -> list[ReviewResponse]:
    """Return immutable chronological review history for a finding."""
    get_finding_model(db, finding_id)
    reviews = db.scalars(
        select(Review)
        .where(Review.finding_id == finding_id)
        .order_by(Review.created_at.asc())
    ).all()
    return [ReviewResponse.model_validate(r) for r in reviews]
