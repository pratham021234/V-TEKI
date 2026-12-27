"""Investigation case management with append-only decision history and audit trail."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import InvestigationOutcome, InvestigationStatus
from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.models.customer import Customer
from app.models.investigation import Investigation, InvestigationHistory
from app.models.risk_snapshot import RiskSnapshot
from app.services.audit_service import record_audit


VALID_STATUSES = {s.value for s in InvestigationStatus}
VALID_OUTCOMES = {o.value for o in InvestigationOutcome}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def serialize_investigation(inv: Investigation, risk_snap: RiskSnapshot | None = None) -> dict[str, Any]:
    return {
        "id": inv.id,
        "customer_id": inv.customer_id,
        "risk_snapshot_id": inv.risk_snapshot_id,
        "risk_score": risk_snap.score if risk_snap else None,
        "risk_category": risk_snap.category if risk_snap else None,
        "as_of": risk_snap.as_of if risk_snap else None,
        "status": inv.status,
        "outcome": inv.outcome,
        "assigned_to": inv.assigned_to,
        "analyst_id": inv.analyst_id,
        "notes": inv.notes,
        "created_at": inv.created_at,
        "updated_at": inv.updated_at,
    }


def create_investigation(
    db: Session,
    *,
    customer_id: str,
    risk_snapshot_id: int | None,
    analyst_id: str,
    actor_role: str,
    assigned_to: str | None = None,
    notes: str = "",
    status: str = InvestigationStatus.OPEN.value,
    outcome: str | None = None,
) -> dict[str, Any]:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    if status not in VALID_STATUSES:
        raise ValidationFailedError(f"Invalid investigation status: {status!r}")
    if outcome is not None and outcome not in VALID_OUTCOMES:
        raise ValidationFailedError(f"Invalid investigation outcome: {outcome!r}")
    if status == InvestigationStatus.CLOSED.value and not outcome:
        raise ValidationFailedError("Closing an investigation requires an explicit outcome.")

    if risk_snapshot_id is not None:
        risk_snap = db.get(RiskSnapshot, risk_snapshot_id)
        if risk_snap is None or risk_snap.customer_id != customer_id:
            raise NotFoundError(
                f"Risk snapshot {risk_snapshot_id} not found for customer '{customer_id}'.",
                error_code="risk_snapshot_not_found",
            )
    else:
        risk_snap = db.execute(
            select(RiskSnapshot)
            .where(RiskSnapshot.customer_id == customer_id)
            .order_by(RiskSnapshot.as_of.desc())
            .limit(1)
        ).scalar_one_or_none()
        if risk_snap is None:
            raise NotFoundError(
                f"No risk snapshot exists for '{customer_id}'. Score customer before opening an investigation.",
                error_code="risk_snapshot_not_found",
            )

    # Prevent duplicate simultaneous active investigation on same snapshot
    dup = db.execute(
        select(Investigation).where(
            Investigation.customer_id == customer_id,
            Investigation.risk_snapshot_id == risk_snap.id,
            Investigation.status.in_([InvestigationStatus.OPEN.value, InvestigationStatus.UNDER_REVIEW.value]),
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise ConflictError(
            f"An active investigation (#{dup.id}) already exists for '{customer_id}' at this risk snapshot.",
            error_code="active_investigation_exists",
            details={"investigation_id": dup.id},
        )

    now = _utc_now()
    inv = Investigation(
        customer_id=customer_id,
        risk_snapshot_id=risk_snap.id,
        status=status,
        outcome=outcome,
        assigned_to=assigned_to or analyst_id,
        analyst_id=analyst_id,
        notes=notes.strip(),
        created_at=now,
        updated_at=now,
    )
    db.add(inv)
    db.flush()

    db.add(
        InvestigationHistory(
            investigation_id=inv.id,
            risk_snapshot_id=risk_snap.id,
            previous_status=None,
            new_status=inv.status,
            previous_outcome=None,
            new_outcome=inv.outcome,
            previous_assigned_to=None,
            new_assigned_to=inv.assigned_to,
            note=inv.notes or "Investigation opened.",
            changed_by=analyst_id,
            changed_at=now,
        )
    )
    record_audit(
        db,
        action="investigation_created",
        actor=analyst_id,
        actor_role=actor_role,
        entity_type="investigation",
        entity_id=str(inv.id),
        details={
            "customer_id": customer_id,
            "risk_snapshot_id": risk_snap.id,
            "status": inv.status,
            "outcome": inv.outcome,
            "assigned_to": inv.assigned_to,
        },
    )
    db.commit()
    db.refresh(inv)
    return serialize_investigation(inv, risk_snap)


def update_investigation(
    db: Session,
    *,
    investigation_id: int,
    analyst_id: str,
    actor_role: str,
    status: str | None = None,
    outcome: str | None = None,
    assigned_to: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise NotFoundError(f"Investigation #{investigation_id} was not found.", error_code="investigation_not_found")

    prev_status = inv.status
    prev_outcome = inv.outcome
    prev_assigned = inv.assigned_to

    new_status = status if status is not None else inv.status
    new_outcome = outcome if outcome is not None else inv.outcome
    new_assigned = assigned_to if assigned_to is not None else inv.assigned_to

    if new_status not in VALID_STATUSES:
        raise ValidationFailedError(f"Invalid investigation status: {new_status!r}")
    if new_outcome is not None and new_outcome not in VALID_OUTCOMES:
        raise ValidationFailedError(f"Invalid investigation outcome: {new_outcome!r}")
    if new_status == InvestigationStatus.CLOSED.value and not new_outcome:
        raise ValidationFailedError("Closing an investigation requires an explicit outcome.")

    now = _utc_now()
    inv.status = new_status
    inv.outcome = new_outcome
    inv.assigned_to = new_assigned
    if notes is not None:
        inv.notes = notes.strip()
    inv.updated_at = now

    db.add(
        InvestigationHistory(
            investigation_id=inv.id,
            risk_snapshot_id=inv.risk_snapshot_id,
            previous_status=prev_status,
            new_status=new_status,
            previous_outcome=prev_outcome,
            new_outcome=new_outcome,
            previous_assigned_to=prev_assigned,
            new_assigned_to=new_assigned,
            note=(notes or "").strip() or f"Status updated from {prev_status} to {new_status}.",
            changed_by=analyst_id,
            changed_at=now,
        )
    )
    record_audit(
        db,
        action="investigation_updated",
        actor=analyst_id,
        actor_role=actor_role,
        entity_type="investigation",
        entity_id=str(inv.id),
        details={
            "customer_id": inv.customer_id,
            "previous_status": prev_status,
            "new_status": new_status,
            "previous_outcome": prev_outcome,
            "new_outcome": new_outcome,
            "assigned_to": new_assigned,
        },
    )
    db.commit()
    db.refresh(inv)
    risk_snap = db.get(RiskSnapshot, inv.risk_snapshot_id)
    return serialize_investigation(inv, risk_snap)


def list_investigations(
    db: Session,
    *,
    status: str | None = None,
    customer_id: str | None = None,
    outcome: str | None = None,
    assigned_to: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(Investigation)
    if status:
        stmt = stmt.where(Investigation.status == status)
    if customer_id:
        stmt = stmt.where(Investigation.customer_id == customer_id)
    if outcome:
        stmt = stmt.where(Investigation.outcome == outcome)
    if assigned_to:
        stmt = stmt.where(Investigation.assigned_to == assigned_to)
    stmt = stmt.order_by(Investigation.updated_at.desc(), Investigation.id.desc())
    items = db.execute(stmt).scalars().all()
    if not items:
        return []
    snap_ids = {i.risk_snapshot_id for i in items}
    snaps = {s.id: s for s in db.execute(select(RiskSnapshot).where(RiskSnapshot.id.in_(snap_ids))).scalars().all()}
    return [serialize_investigation(i, snaps.get(i.risk_snapshot_id)) for i in items]


def get_investigation_history(db: Session, investigation_id: int) -> list[dict[str, Any]]:
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise NotFoundError(f"Investigation #{investigation_id} was not found.", error_code="investigation_not_found")
    rows = db.execute(
        select(InvestigationHistory)
        .where(InvestigationHistory.investigation_id == investigation_id)
        .order_by(InvestigationHistory.changed_at.asc(), InvestigationHistory.id.asc())
    ).scalars().all()
    return [
        {
            "id": r.id,
            "investigation_id": r.investigation_id,
            "risk_snapshot_id": r.risk_snapshot_id,
            "previous_status": r.previous_status,
            "new_status": r.new_status,
            "previous_outcome": r.previous_outcome,
            "new_outcome": r.new_outcome,
            "previous_assigned_to": r.previous_assigned_to,
            "new_assigned_to": r.new_assigned_to,
            "note": r.note,
            "changed_by": r.changed_by,
            "changed_at": r.changed_at,
        }
        for r in rows
    ]
