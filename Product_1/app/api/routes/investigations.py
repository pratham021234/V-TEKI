"""Investigation case management and append-only decision history endpoints."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_any_user
from app.core.exceptions import NotFoundError
from app.database.connection import get_db
from app.models.investigation import Investigation
from app.models.risk_snapshot import RiskSnapshot
from app.schemas.domain import InvestigationCreateRequest, InvestigationUpdateRequest
from app.services.investigation_service import (
    create_investigation,
    get_investigation_history,
    list_investigations,
    serialize_investigation,
    update_investigation,
)

router = APIRouter(prefix="/investigations", tags=["Investigations"])


@router.get("")
def get_investigations(
    status: Optional[str] = Query(default=None),
    customer_id: Optional[str] = Query(default=None),
    outcome: Optional[str] = Query(default=None),
    assigned_to: Optional[str] = Query(default=None),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = list_investigations(
        db, status=status, customer_id=customer_id, outcome=outcome, assigned_to=assigned_to
    )
    return {"total": len(items), "items": items}


@router.post("", status_code=201)
def create_case(
    payload: InvestigationCreateRequest,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_investigation(
        db,
        customer_id=payload.customer_id,
        risk_snapshot_id=payload.risk_snapshot_id,
        analyst_id=current_user.username,
        actor_role=current_user.role,
        assigned_to=payload.assigned_to,
        notes=payload.notes,
        status=payload.status,
        outcome=payload.outcome,
    )


@router.get("/{investigation_id}")
def get_case(
    investigation_id: int,
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise NotFoundError(f"Investigation #{investigation_id} was not found.")
    snap = db.get(RiskSnapshot, inv.risk_snapshot_id)
    return {
        **serialize_investigation(inv, snap),
        "history": get_investigation_history(db, investigation_id),
    }


@router.patch("/{investigation_id}")
def patch_case(
    investigation_id: int,
    payload: InvestigationUpdateRequest,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_investigation(
        db,
        investigation_id=investigation_id,
        analyst_id=current_user.username,
        actor_role=current_user.role,
        status=payload.status,
        outcome=payload.outcome,
        assigned_to=payload.assigned_to,
        notes=payload.notes,
    )


@router.get("/{investigation_id}/history")
def case_history(
    investigation_id: int,
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "investigation_id": investigation_id,
        "history": get_investigation_history(db, investigation_id),
    }
