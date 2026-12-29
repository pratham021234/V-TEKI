"""Append-only audit logging service for WorkFlowGuard.

Audit logs cannot be updated or deleted through this service (and the ORM
model itself rejects update/delete operations).
"""

from __future__ import annotations

import uuid
from enum import Enum
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.states import WorkflowState
from app.models.audit import AuditLog


class AuditAction(str, Enum):
    """Standardized Stage 2 through Stage 7 audit event action names."""

    REQUEST_SUBMITTED = "REQUEST_SUBMITTED"
    REQUEST_CLASSIFICATION_STARTED = "REQUEST_CLASSIFICATION_STARTED"
    REQUEST_CLASSIFIED = "REQUEST_CLASSIFIED"
    REQUEST_EXTRACTION_COMPLETED = "REQUEST_EXTRACTION_COMPLETED"
    REQUEST_NEEDS_INFORMATION = "REQUEST_NEEDS_INFORMATION"
    REQUEST_CLASSIFICATION_FAILED = "REQUEST_CLASSIFICATION_FAILED"
    REQUEST_RECLASSIFIED = "REQUEST_RECLASSIFIED"
    DUPLICATE_SUBMISSION_DETECTED = "DUPLICATE_SUBMISSION_DETECTED"
    MONETARY_NORMALIZATION_STARTED = "MONETARY_NORMALIZATION_STARTED"
    MONETARY_NORMALIZATION_COMPLETED = "MONETARY_NORMALIZATION_COMPLETED"
    MONETARY_NORMALIZATION_FAILED = "MONETARY_NORMALIZATION_FAILED"
    MONETARY_NORMALIZATION_REQUIRES_REVIEW = "MONETARY_NORMALIZATION_REQUIRES_REVIEW"
    POLICY_EVALUATION_STARTED = "POLICY_EVALUATION_STARTED"
    POLICY_RULE_MATCHED = "POLICY_RULE_MATCHED"
    POLICY_EVALUATION_COMPLETED = "POLICY_EVALUATION_COMPLETED"
    POLICY_EVALUATION_BLOCKED = "POLICY_EVALUATION_BLOCKED"
    APPROVER_ROUTING_STARTED = "APPROVER_ROUTING_STARTED"
    APPROVER_ASSIGNED = "APPROVER_ASSIGNED"
    APPROVER_ROUTING_FAILED = "APPROVER_ROUTING_FAILED"
    HUMAN_APPROVAL_STARTED = "HUMAN_APPROVAL_STARTED"
    REQUEST_APPROVED = "REQUEST_APPROVED"
    REQUEST_REJECTED = "REQUEST_REJECTED"
    HUMAN_APPROVAL_DENIED = "HUMAN_APPROVAL_DENIED"
    HUMAN_REJECTION_DENIED = "HUMAN_REJECTION_DENIED"
    INTEGRATION_SIMULATION_STARTED = "INTEGRATION_SIMULATION_STARTED"
    INTEGRATION_SIMULATION_SUCCEEDED = "INTEGRATION_SIMULATION_SUCCEEDED"
    INTEGRATION_SIMULATION_FAILED = "INTEGRATION_SIMULATION_FAILED"
    EXECUTION_REQUESTED = "EXECUTION_REQUESTED"
    EXECUTION_AUTHORIZATION_DENIED = "EXECUTION_AUTHORIZATION_DENIED"
    EXECUTION_STARTED = "EXECUTION_STARTED"
    EXECUTION_SUCCEEDED = "EXECUTION_SUCCEEDED"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    EXECUTION_DUPLICATE_SUPPRESSED = "EXECUTION_DUPLICATE_SUPPRESSED"
    EXECUTION_RETRY_REQUESTED = "EXECUTION_RETRY_REQUESTED"
    EXECUTION_RETRY_STARTED = "EXECUTION_RETRY_STARTED"
    EXECUTION_RETRY_SUCCEEDED = "EXECUTION_RETRY_SUCCEEDED"
    EXECUTION_RETRY_FAILED = "EXECUTION_RETRY_FAILED"
    EXECUTION_RECOVERY_REQUIRED = "EXECUTION_RECOVERY_REQUIRED"


def generate_event_id() -> str:
    """Generate a unique human-readable audit event identifier."""
    return f"AUD-{uuid.uuid4().hex[:12].upper()}"


def _normalize_status(value: WorkflowState | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, WorkflowState):
        return value.value
    return value


def record_audit_event(
    db: Session,
    *,
    action: AuditAction | str,
    actor_id: str,
    request_db_id: str | None = None,
    previous_status: WorkflowState | str | None = None,
    new_status: WorkflowState | str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append a new immutable audit event to the current SQLAlchemy session.

    The caller controls transaction commit/rollback so audit entries participate
    atomically in the surrounding workflow transaction.
    """
    action_value = action.value if isinstance(action, AuditAction) else str(action).strip()
    cleaned_actor = (actor_id or "").strip() or "SYSTEM"

    entry = AuditLog(
        event_id=generate_event_id(),
        request_id=request_db_id,
        actor_id=cleaned_actor,
        action=action_value,
        previous_status=_normalize_status(previous_status),
        new_status=_normalize_status(new_status),
        details=dict(details) if details else {},
    )
    db.add(entry)
    return entry


def list_audit_events_for_request(
    db: Session,
    request_db_id: str,
) -> list[AuditLog]:
    """Return all audit log entries for a request in chronological insertion order."""
    dialect = db.bind.dialect.name if db.bind is not None else ""
    tie_breaker = text("rowid ASC") if dialect == "sqlite" else AuditLog.id.asc()
    stmt = (
        select(AuditLog)
        .where(AuditLog.request_id == request_db_id)
        .order_by(AuditLog.timestamp.asc(), tie_breaker)
    )
    return list(db.scalars(stmt).all())
