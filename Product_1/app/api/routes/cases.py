"""Prompt 07 Investigation Workflow & Case Management REST API (/api/v1/cases)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_any_user
from app.database.connection import get_db
from app.schemas.case import (
    CaseAssignRequest,
    CaseCreateRequest,
    CaseDecisionCreateRequest,
    CaseEvidenceCreateRequest,
    CaseNoteCorrectionRequest,
    CaseNoteCreateRequest,
    CaseReopenRequest,
    CaseTransitionRequest,
    CaseUnassignRequest,
    CaseUpdateRequest,
)
from app.services.case_service import (
    add_evidence,
    add_note,
    assign_case,
    correct_note,
    create_case,
    get_case_detail,
    get_case_timeline,
    get_dashboard_summary,
    get_evidence_detail,
    get_sla_summary,
    get_workload_summary,
    list_active_users,
    list_assignments,
    list_cases,
    list_decisions,
    list_evidence,
    list_notes,
    record_decision,
    reopen_case,
    transition_case_status,
    unassign_case,
    update_case,
)

router = APIRouter(prefix="/cases", tags=["Case Management"])


def _req_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


# ---------------------------------------------------------------------------
# Static routes MUST be registered before /{case_id}
# ---------------------------------------------------------------------------
@router.get("/dashboard/summary")
def dashboard_summary(
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_dashboard_summary(db, actor=current_user.username, actor_role=current_user.role)


@router.get("/sla/summary")
def sla_summary(
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_sla_summary(db, actor=current_user.username, actor_role=current_user.role)


@router.get("/workload")
def workload_summary(
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_workload_summary(db, actor=current_user.username, actor_role=current_user.role)


@router.get("/users")
def active_users(
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = list_active_users(db)
    return {"total": len(items), "items": items}


@router.get("/queues/my")
def my_queue(
    status: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    overdue_only: bool = Query(default=False),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="priority_due"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_cases(
        db,
        status=status,
        priority=priority,
        assigned_to=current_user.username,
        overdue_only=overdue_only,
        search=search,
        sort_by=sort_by,
        offset=offset,
        limit=limit,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/queues/unassigned")
def unassigned_queue(
    status: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    overdue_only: bool = Query(default=False),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="priority_due"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_cases(
        db,
        status=status,
        priority=priority,
        unassigned_only=True,
        overdue_only=overdue_only,
        search=search,
        sort_by=sort_by,
        offset=offset,
        limit=limit,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/queues/team")
def team_queue(
    status: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    assigned_to: Optional[str] = Query(default=None),
    overdue_only: bool = Query(default=False),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="priority_due"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_cases(
        db,
        status=status,
        priority=priority,
        assigned_to=assigned_to,
        overdue_only=overdue_only,
        search=search,
        sort_by=sort_by,
        offset=offset,
        limit=limit,
        actor=current_user.username,
        actor_role=current_user.role,
    )


# ---------------------------------------------------------------------------
# Case CRUD & Lifecycle
# ---------------------------------------------------------------------------
@router.post("", status_code=201)
def create_case_endpoint(
    payload: CaseCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_case(
        db,
        customer_id=payload.customer_id,
        title=payload.title,
        description=payload.description,
        case_type=payload.case_type,
        priority=payload.priority,
        initial_rationale=payload.initial_rationale,
        source_type=payload.source_type,
        source_reference=payload.source_reference,
        assigned_to=payload.assigned_to,
        risk_snapshot_id=payload.risk_snapshot_id,
        anomaly_result_id=payload.anomaly_result_id,
        feature_snapshot_id=payload.feature_snapshot_id,
        allow_duplicate=payload.allow_duplicate,
        duplicate_override_reason=payload.duplicate_override_reason,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.get("")
def list_cases_endpoint(
    status: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    assigned_to: Optional[str] = Query(default=None),
    customer_id: Optional[str] = Query(default=None),
    overdue_only: bool = Query(default=False),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="priority_due"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_cases(
        db,
        status=status,
        priority=priority,
        assigned_to=assigned_to,
        customer_id=customer_id,
        overdue_only=overdue_only,
        date_from=date_from,
        date_to=date_to,
        search=search,
        sort_by=sort_by,
        offset=offset,
        limit=limit,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/{case_id}")
def get_case_endpoint(
    case_id: int,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_case_detail(
        db,
        case_id,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.patch("/{case_id}")
def patch_case_endpoint(
    case_id: int,
    payload: CaseUpdateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_case(
        db,
        case_id,
        title=payload.title,
        description=payload.description,
        case_type=payload.case_type,
        priority=payload.priority,
        expected_version=payload.expected_version,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.post("/{case_id}/transition")
def transition_endpoint(
    case_id: int,
    payload: CaseTransitionRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return transition_case_status(
        db,
        case_id,
        new_status=payload.new_status,
        reason=payload.reason,
        note=payload.note,
        closure_outcome=payload.closure_outcome,
        closure_summary=payload.closure_summary,
        expected_version=payload.expected_version,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.post("/{case_id}/reopen")
def reopen_endpoint(
    case_id: int,
    payload: CaseReopenRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reopen_case(
        db,
        case_id,
        reason=payload.reason,
        note=payload.note,
        expected_version=payload.expected_version,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


# ---------------------------------------------------------------------------
# Assignment
# ---------------------------------------------------------------------------
@router.post("/{case_id}/assign")
def assign_endpoint(
    case_id: int,
    payload: CaseAssignRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return assign_case(
        db,
        case_id,
        assignee=payload.assignee,
        reason=payload.reason,
        expected_version=payload.expected_version,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.post("/{case_id}/unassign")
def unassign_endpoint(
    case_id: int,
    payload: CaseUnassignRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return unassign_case(
        db,
        case_id,
        reason=payload.reason,
        expected_version=payload.expected_version,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.get("/{case_id}/assignments")
def assignments_endpoint(
    case_id: int,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = list_assignments(db, case_id, actor=current_user.username, actor_role=current_user.role)
    return {"case_id": case_id, "total": len(items), "items": items}


# ---------------------------------------------------------------------------
# Notes & Corrections
# ---------------------------------------------------------------------------
@router.post("/{case_id}/notes", status_code=201)
def add_note_endpoint(
    case_id: int,
    payload: CaseNoteCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return add_note(
        db,
        case_id,
        note_type=payload.note_type,
        content=payload.content,
        is_sensitive=payload.is_sensitive,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.get("/{case_id}/notes")
def list_notes_endpoint(
    case_id: int,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = list_notes(db, case_id, actor=current_user.username, actor_role=current_user.role)
    return {"case_id": case_id, "total": len(items), "items": items}


@router.post("/{case_id}/notes/{note_id}/corrections", status_code=201)
def correct_note_endpoint(
    case_id: int,
    note_id: int,
    payload: CaseNoteCorrectionRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return correct_note(
        db,
        case_id,
        note_id,
        new_content=payload.new_content,
        correction_reason=payload.correction_reason,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


# ---------------------------------------------------------------------------
# Structured Evidence
# ---------------------------------------------------------------------------
@router.post("/{case_id}/evidence", status_code=201)
def add_evidence_endpoint(
    case_id: int,
    payload: CaseEvidenceCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return add_evidence(
        db,
        case_id,
        evidence_type=payload.evidence_type,
        title=payload.title,
        description=payload.description,
        source_type=payload.source_type,
        source_reference=payload.source_reference,
        captured_at=payload.captured_at,
        metadata=payload.metadata,
        is_sensitive=payload.is_sensitive,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.get("/{case_id}/evidence")
def list_evidence_endpoint(
    case_id: int,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = list_evidence(db, case_id, actor=current_user.username, actor_role=current_user.role)
    return {"case_id": case_id, "total": len(items), "items": items}


@router.get("/{case_id}/evidence/{evidence_id}")
def get_evidence_endpoint(
    case_id: int,
    evidence_id: int,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_evidence_detail(
        db,
        case_id,
        evidence_id,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


# ---------------------------------------------------------------------------
# Decisions & Timeline
# ---------------------------------------------------------------------------
@router.post("/{case_id}/decisions", status_code=201)
def record_decision_endpoint(
    case_id: int,
    payload: CaseDecisionCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return record_decision(
        db,
        case_id,
        decision=payload.decision,
        findings=payload.findings,
        rationale=payload.rationale,
        supporting_evidence_references=payload.supporting_evidence_references,
        no_evidence_reason=payload.no_evidence_reason,
        requires_follow_up=payload.requires_follow_up,
        follow_up_summary=payload.follow_up_summary,
        actor=current_user.username,
        actor_role=current_user.role,
        request_id=_req_id(request),
    )


@router.get("/{case_id}/decisions")
def list_decisions_endpoint(
    case_id: int,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = list_decisions(db, case_id, actor=current_user.username, actor_role=current_user.role)
    return {"case_id": case_id, "total": len(items), "items": items}


@router.get("/{case_id}/timeline")
def timeline_endpoint(
    case_id: int,
    event_type: Optional[str] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_case_timeline(
        db,
        case_id,
        event_type=event_type,
        offset=offset,
        limit=limit,
        actor=current_user.username,
        actor_role=current_user.role,
    )
