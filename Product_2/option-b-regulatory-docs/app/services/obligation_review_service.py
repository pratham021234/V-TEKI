"""Human review workflow service for the persistent obligation register.

Supports:
    - approve (optional note; verifies exact source span before approval)
    - reject (requires meaningful rejection rationale)
    - needs_clarification (requires clarification reason)

All review actions preserve original extracted wording, classification,
offsets, and source hash verbatim, and record immutable audit log events
without copying sensitive source content into logs.
"""

from __future__ import annotations

from sqlalchemy import Engine, select
from sqlalchemy.orm import sessionmaker

from app.core.constants import AuditStatus, ReviewStatus, Role
from app.core.exceptions import (
    InvalidReviewActionError,
    ObligationNotFoundError,
    SourceIntegrityError,
)
from app.database.base import utc_now
from app.database.connection import get_engine
from app.models.user import User
from app.repositories import document_repository, obligation_repository
from app.schemas.obligation_registry import ReviewActionResult
from app.services.audit_service import record_audit_event, record_audit_event_isolated
from app.services.obligation_registry_service import (
    obligation_to_record,
    verify_source_span_against_db,
)

_ALLOWED_DECISION_STATUSES: frozenset[str] = frozenset(
    {
        ReviewStatus.APPROVED.value,
        ReviewStatus.REJECTED.value,
        ReviewStatus.NEEDS_CLARIFICATION.value,
    }
)

_ACTION_MAP: dict[str, str] = {
    ReviewStatus.APPROVED.value: "OBLIGATION_APPROVED",
    ReviewStatus.REJECTED.value: "OBLIGATION_REJECTED",
    ReviewStatus.NEEDS_CLARIFICATION.value: "OBLIGATION_NEEDS_CLARIFICATION",
}


def apply_review_action(
    obligation_id: str,
    status: str | ReviewStatus,
    reviewer_user_id: str,
    note: str | None = None,
    *,
    engine: Engine | None = None,
) -> ReviewActionResult:
    """Apply and audit a validated human review decision on a persisted obligation."""
    raw_status = status.value if isinstance(status, ReviewStatus) else str(status).strip().lower()
    clean_note = note.strip() if isinstance(note, str) and note.strip() else None
    target_engine = engine or get_engine()
    factory = sessionmaker(
        bind=target_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    # Validate status before mutating anything.
    if raw_status not in _ALLOWED_DECISION_STATUSES:
        record_audit_event_isolated(
            target_engine,
            action="OBLIGATION_REVIEW_REJECTED",
            resource=f"obligation:{obligation_id}",
            status=AuditStatus.DENIED,
            role=Role.COMPLIANCE_OFFICER.value,
            user_id=None,
            details={
                "obligation_id": obligation_id,
                "attempted_status": raw_status,
                "reason": "invalid_review_status",
            },
        )
        raise InvalidReviewActionError(
            f"Invalid review status '{raw_status}'. Allowed review decisions: "
            f"{sorted(_ALLOWED_DECISION_STATUSES)}."
        )

    if raw_status in {ReviewStatus.REJECTED.value, ReviewStatus.NEEDS_CLARIFICATION.value} and not clean_note:
        record_audit_event_isolated(
            target_engine,
            action="OBLIGATION_REVIEW_REJECTED",
            resource=f"obligation:{obligation_id}",
            status=AuditStatus.DENIED,
            role=Role.COMPLIANCE_OFFICER.value,
            user_id=None,
            details={
                "obligation_id": obligation_id,
                "attempted_status": raw_status,
                "reason": "missing_required_note",
            },
        )
        raise InvalidReviewActionError(
            f"Review action '{raw_status}' requires a non-empty reviewer note."
        )

    with factory() as session:
        reviewer = session.scalar(select(User).where(User.user_id == reviewer_user_id))
        if reviewer is None or not reviewer.is_active:
            record_audit_event_isolated(
                target_engine,
                action="OBLIGATION_REVIEW_REJECTED",
                resource=f"obligation:{obligation_id}",
                status=AuditStatus.DENIED,
                role=Role.COMPLIANCE_OFFICER.value,
                user_id=None,
                details={
                    "obligation_id": obligation_id,
                    "attempted_status": raw_status,
                    "reason": "invalid_or_inactive_reviewer",
                },
            )
            raise InvalidReviewActionError(
                f"Reviewer '{reviewer_user_id}' does not exist or is inactive."
            )

        obl = obligation_repository.get_by_obligation_id(session, obligation_id)
        if obl is None:
            record_audit_event_isolated(
                target_engine,
                action="OBLIGATION_REVIEW_REJECTED",
                resource=f"obligation:{obligation_id}",
                status=AuditStatus.FAILURE,
                role=reviewer.role,
                user_id=reviewer.user_id,
                details={
                    "obligation_id": obligation_id,
                    "attempted_status": raw_status,
                    "reason": "obligation_not_found",
                },
            )
            raise ObligationNotFoundError(f"Obligation '{obligation_id}' not found.")

        # Re-verify source traceability before allowing approval.
        source_verified = False
        try:
            doc, _sec = verify_source_span_against_db(
                session,
                document_id=obl.document_id,
                section_ref=obl.section_ref,
                source_hash=obl.document_content_hash,
                start_offset=obl.start_offset,
                end_offset=obl.end_offset,
                wording=obl.wording,
            )
            source_verified = True
        except SourceIntegrityError as exc:
            if raw_status == ReviewStatus.APPROVED.value:
                record_audit_event_isolated(
                    target_engine,
                    action="OBLIGATION_REVIEW_REJECTED",
                    resource=f"obligation:{obl.obligation_id}",
                    status=AuditStatus.DENIED,
                    role=reviewer.role,
                    user_id=reviewer.user_id,
                    details={
                        "obligation_id": obl.obligation_id,
                        "attempted_status": raw_status,
                        "reason": "unverifiable_source_span",
                    },
                )
                raise SourceIntegrityError(
                    f"Cannot approve '{obl.obligation_id}': source verification failed ({exc})."
                ) from exc
            doc = document_repository.get_document_by_id(session, obl.document_id)

        previous_status = obl.review_status
        idempotent_repeat = (
            previous_status == raw_status
            and obl.reviewed_by == reviewer.user_id
            and (obl.review_note or None) == clean_note
        )
        reviewed_at = obl.reviewed_at if (idempotent_repeat and obl.reviewed_at is not None) else utc_now()

        if not idempotent_repeat:
            obl.review_status = raw_status
            obl.reviewed_by = reviewer.user_id
            obl.reviewed_at = reviewed_at
            obl.review_note = clean_note
            obl.updated_at = reviewed_at

        record_audit_event(
            session,
            action=_ACTION_MAP[raw_status],
            resource=f"obligation:{obl.obligation_id}",
            status=AuditStatus.SUCCESS,
            role=reviewer.role,
            user_id=reviewer.user_id,
            details={
                "obligation_id": obl.obligation_id,
                "document_id": obl.document_id,
                "previous_status": previous_status,
                "new_status": raw_status,
                "source_verified": source_verified,
                "idempotent_repeat": idempotent_repeat,
                "has_note": clean_note is not None,
            },
        )
        session.commit()

        access_level = doc.access_level if doc is not None else "restricted"
        record = obligation_to_record(obl, access_level)

        return ReviewActionResult(
            obligation_id=obl.obligation_id,
            previous_status=previous_status,
            new_status=ReviewStatus(raw_status),
            reviewed_by=reviewer.user_id,
            reviewed_at=reviewed_at,
            review_note=clean_note,
            source_verified=source_verified,
            idempotent_repeat=idempotent_repeat,
            obligation=record,
        )


def approve_obligation(
    obligation_id: str,
    reviewer_user_id: str,
    note: str | None = None,
    *,
    engine: Engine | None = None,
) -> ReviewActionResult:
    return apply_review_action(
        obligation_id,
        ReviewStatus.APPROVED,
        reviewer_user_id,
        note=note,
        engine=engine,
    )


def reject_obligation(
    obligation_id: str,
    reviewer_user_id: str,
    note: str,
    *,
    engine: Engine | None = None,
) -> ReviewActionResult:
    return apply_review_action(
        obligation_id,
        ReviewStatus.REJECTED,
        reviewer_user_id,
        note=note,
        engine=engine,
    )


def mark_needs_clarification(
    obligation_id: str,
    reviewer_user_id: str,
    note: str,
    *,
    engine: Engine | None = None,
) -> ReviewActionResult:
    return apply_review_action(
        obligation_id,
        ReviewStatus.NEEDS_CLARIFICATION,
        reviewer_user_id,
        note=note,
        engine=engine,
    )
