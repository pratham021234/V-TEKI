"""Governance remediation tracking service (never modifies source CSV files)."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import DataSentinelError
from app.database.connection import utc_now
from app.models import AuditLog, RemediationAction
from app.schemas.governance import (
    FindingStatus,
    RemediationCreateRequest,
    RemediationResponse,
    RemediationStatus,
    RemediationUpdateRequest,
)
from app.services.finding_service import get_finding_model

logger = logging.getLogger(__name__)
_SYSTEM_ACTOR = "system"

_ALLOWED_REMEDIATION_TRANSITIONS: dict[str, frozenset[RemediationStatus]] = {
    RemediationStatus.OPEN.value: frozenset(
        {
            RemediationStatus.IN_PROGRESS,
            RemediationStatus.COMPLETED,
            RemediationStatus.CANCELLED,
        }
    ),
    RemediationStatus.IN_PROGRESS.value: frozenset(
        {
            RemediationStatus.COMPLETED,
            RemediationStatus.CANCELLED,
        }
    ),
    RemediationStatus.COMPLETED.value: frozenset(),
    RemediationStatus.CANCELLED.value: frozenset(),
}


def get_remediation_model(db: Session, remediation_id: str) -> RemediationAction:
    """Retrieve a ``RemediationAction`` row or raise 404."""
    action = db.get(RemediationAction, remediation_id)
    if action is None:
        raise DataSentinelError(
            f"Remediation action '{remediation_id}' was not found.",
            status_code=404,
            error_code="remediation_not_found",
        )
    return action


def create_remediation(
    db: Session,
    finding_id: str,
    payload: RemediationCreateRequest,
) -> RemediationResponse:
    """Create a governance remediation task linked to a valid finding."""
    finding = get_finding_model(db, finding_id)
    if finding.status == FindingStatus.FALSE_POSITIVE.value:
        raise DataSentinelError(
            "Cannot create a remediation action for a dismissed FALSE_POSITIVE finding.",
            status_code=409,
            error_code="finding_dismissed",
        )

    action = RemediationAction(
        remediation_id=f"REM-{uuid.uuid4().hex[:12].upper()}",
        finding_id=finding.finding_id,
        action_type=payload.action_type,
        assigned_to=payload.assigned_to,
        description=payload.description,
        priority=payload.priority.value,
        status=RemediationStatus.OPEN.value,
        due_date=payload.due_date,
        completion_notes=None,
        completed_at=None,
    )
    db.add(action)
    db.flush()

    db.add(
        AuditLog(
            event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            source_id=finding.source_id,
            finding_id=finding.finding_id,
            actor=_SYSTEM_ACTOR,
            action="REMEDIATION_CREATED",
            entity_type="remediation_action",
            entity_id=action.remediation_id,
            previous_status=None,
            new_status=action.status,
            details={
                "action_type": action.action_type,
                "assigned_to": action.assigned_to,
                "priority": action.priority,
            },
        )
    )
    db.commit()
    db.refresh(action)
    logger.info("Created remediation %s for finding %s.", action.remediation_id, finding.finding_id)
    return RemediationResponse.model_validate(action)


def list_remediations(
    db: Session,
    *,
    finding_id: str | None = None,
    status: str | None = None,
) -> list[RemediationResponse]:
    """List remediation actions with optional finding/status filtering."""
    if finding_id is not None:
        get_finding_model(db, finding_id)

    stmt = select(RemediationAction)
    if finding_id is not None:
        stmt = stmt.where(RemediationAction.finding_id == finding_id)
    if status is not None:
        stmt = stmt.where(RemediationAction.status == status.upper())
    stmt = stmt.order_by(RemediationAction.created_at.desc())

    return [RemediationResponse.model_validate(row) for row in db.scalars(stmt).all()]


def get_remediation(db: Session, remediation_id: str) -> RemediationResponse:
    """Retrieve a single remediation action by ID."""
    return RemediationResponse.model_validate(get_remediation_model(db, remediation_id))


def update_remediation(
    db: Session,
    remediation_id: str,
    payload: RemediationUpdateRequest,
) -> RemediationResponse:
    """Update a remediation action with strict status-transition validation."""
    action = get_remediation_model(db, remediation_id)
    finding = get_finding_model(db, action.finding_id)
    fields = payload.model_fields_set
    if not fields:
        return RemediationResponse.model_validate(action)

    previous_status = action.status
    audit_action = "REMEDIATION_UPDATED"

    if "status" in fields and payload.status is not None and payload.status.value != action.status:
        allowed = _ALLOWED_REMEDIATION_TRANSITIONS.get(action.status, frozenset())
        if payload.status not in allowed:
            raise DataSentinelError(
                f"Invalid remediation status transition from '{action.status}' "
                f"to '{payload.status.value}'.",
                status_code=409,
                error_code="invalid_remediation_transition",
            )
        if payload.status == RemediationStatus.COMPLETED:
            notes = (
                payload.completion_notes
                if "completion_notes" in fields
                else action.completion_notes
            )
            if not notes or not notes.strip():
                raise DataSentinelError(
                    "completion_notes are required when marking a remediation as COMPLETED.",
                    status_code=422,
                    error_code="completion_notes_required",
                )
            action.completion_notes = notes.strip()
            action.completed_at = utc_now()
            audit_action = "REMEDIATION_COMPLETED"
        action.status = payload.status.value

    if "assigned_to" in fields and payload.assigned_to is not None:
        action.assigned_to = payload.assigned_to
    if "description" in fields and payload.description is not None:
        action.description = payload.description
    if "priority" in fields and payload.priority is not None:
        action.priority = payload.priority.value
    if "due_date" in fields:
        action.due_date = payload.due_date
    if "completion_notes" in fields and payload.completion_notes is not None:
        action.completion_notes = payload.completion_notes

    db.add(
        AuditLog(
            event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            source_id=finding.source_id,
            finding_id=finding.finding_id,
            actor=_SYSTEM_ACTOR,
            action=audit_action,
            entity_type="remediation_action",
            entity_id=action.remediation_id,
            previous_status=previous_status,
            new_status=action.status,
            details={"updated_fields": sorted(fields)},
        )
    )
    db.commit()
    db.refresh(action)
    logger.info(
        "Updated remediation %s (%s -> %s).",
        action.remediation_id,
        previous_status,
        action.status,
    )
    return RemediationResponse.model_validate(action)
