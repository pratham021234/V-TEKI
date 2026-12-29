"""Transactional human approval, rejection, queue, and history service (Stage 5).

Security and integrity guarantees:
- Only the exact active employee assigned to a pending ``Approval`` row may
  approve or reject that request (role match alone is insufficient).
- Self-approval and self-rejection are always prohibited.
- Conditional SQL ``UPDATE ... WHERE`` guards protect both ``approvals`` and
  ``requests`` against concurrent conflicting decisions on SQLite.
- Rejections leave ``approvals.approved_at`` as ``NULL`` while recording the
  exact ``decided_at`` timestamp in ``extracted_data["approval_decision"]``
  and append-only ``audit_logs``.
- Approved requests remain in ``APPROVED`` status; no tool execution occurs here.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, selectinload

from app.core.security import (
    InactiveEmployeeError,
    SelfApprovalError,
    UnauthorizedRoleError,
    ensure_not_self_approval,
    require_active_employee,
    require_role,
)
from app.core.states import (
    ApprovalDecision,
    WorkflowState,
    validate_state_transition,
)
from app.models.approval import Approval
from app.models.employee import Employee
from app.models.extraction import RequestExtraction
from app.models.request import Request
from app.schemas.approval import (
    MAX_DECISION_COMMENT_LENGTH,
    ApprovalHistoryItem,
    ApprovalHistoryResponse,
    PendingApprovalQueueItem,
    PendingApprovalQueueResponse,
    RequestApprovalSummary,
)
from app.schemas.request import EmployeeSummary
from app.services.audit_service import AuditAction, record_audit_event
from app.services.request_processor import (
    RequestNotFoundError,
    find_request,
    get_request_extraction,
)

logger = logging.getLogger(__name__)


class ApprovalError(Exception):
    """Domain error carrying an explicit HTTP status code for approval workflows."""

    def __init__(self, message: str, *, status_code: int, error_code: str) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


@dataclass(frozen=True)
class ApprovalDecisionResult:
    """Persisted outcome of a human approve or reject action."""

    request: Request
    approval: Approval
    approver: Employee
    decided_at: datetime
    decision_comment: str | None


def _get_latest_approval(db: Session, request_db_id: str) -> Approval | None:
    stmt = (
        select(Approval)
        .where(Approval.request_id == request_db_id)
        .order_by(Approval.created_at.desc(), Approval.id.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def _record_denial_audit(
    db: Session,
    *,
    is_approve: bool,
    actor_id: str,
    request: Request,
    approval: Approval | None,
    assigned_approver_code: str | None,
    error_code: str,
    reason: str,
) -> None:
    action = (
        AuditAction.HUMAN_APPROVAL_DENIED
        if is_approve
        else AuditAction.HUMAN_REJECTION_DENIED
    )
    try:
        record_audit_event(
            db,
            action=action,
            actor_id=actor_id,
            request_db_id=request.id,
            previous_status=request.status,
            new_status=request.status,
            details={
                "request_id": request.request_id,
                "approval_id": approval.id if approval else None,
                "assigned_approver_id": assigned_approver_code,
                "attempted_decision": "approved" if is_approve else "rejected",
                "error_code": error_code,
                "reason": reason,
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to persist denial audit event for request '%s'.", request.request_id)


def _validate_comment(comment: str | None, *, is_approve: bool) -> str | None:
    if comment is None:
        if not is_approve:
            raise ApprovalError(
                "Rejection comment is required and cannot be empty or whitespace.",
                status_code=422,
                error_code="missing_rejection_comment",
            )
        return None
    cleaned = comment.strip()
    if len(cleaned) > MAX_DECISION_COMMENT_LENGTH:
        raise ApprovalError(
            f"Decision comment exceeds maximum length of {MAX_DECISION_COMMENT_LENGTH} characters.",
            status_code=422,
            error_code="comment_too_long",
        )
    if not cleaned:
        if not is_approve:
            raise ApprovalError(
                "Rejection comment is required and cannot be empty or whitespace.",
                status_code=422,
                error_code="missing_rejection_comment",
            )
        return None
    return cleaned


def _parse_iso_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _build_extraction_summary(extraction: RequestExtraction | None) -> dict[str, Any]:
    if extraction is None:
        return {}
    data = extraction.extracted_data or {}
    summary: dict[str, Any] = {"category": extraction.category}
    if extraction.category == "invoice":
        summary.update(
            {
                "invoice_number": extraction.invoice_number,
                "amount_text": data.get("amount_text"),
                "amount": f"{extraction.amount:.2f}" if extraction.amount is not None else None,
                "currency": extraction.currency,
            }
        )
    elif extraction.category == "system_access":
        summary.update(
            {
                "system_name": extraction.system_name,
                "requested_access_level": data.get("requested_access_level"),
            }
        )
    elif extraction.category == "leave":
        summary.update(
            {
                "leave_start_date": extraction.leave_start_date.isoformat() if extraction.leave_start_date else None,
                "leave_end_date": extraction.leave_end_date.isoformat() if extraction.leave_end_date else None,
                "leave_duration": extraction.leave_duration,
                "leave_type": data.get("leave_type"),
            }
        )
    elif extraction.category == "equipment":
        summary.update(
            {
                "equipment_type": extraction.equipment_type,
                "quantity": data.get("quantity"),
                "specifications": data.get("specifications", []),
            }
        )
    return summary


def build_request_approval_summary(
    db: Session,
    request_db_id: str,
    extraction: RequestExtraction | None,
) -> RequestApprovalSummary | None:
    """Build the current approval summary for ``GET /api/requests/{request_id}``."""
    approval = _get_latest_approval(db, request_db_id)
    if approval is None:
        return None
    approver = db.get(Employee, approval.approver_employee_id)
    if approver is None:
        return None

    meta = (extraction.extracted_data or {}).get("approval_decision") if extraction else None
    decided_at: datetime | None = approval.approved_at
    if decided_at is None and isinstance(meta, dict):
        decided_at = _parse_iso_datetime(meta.get("decided_at"))

    return RequestApprovalSummary(
        approval_id=approval.id,
        decision=approval.decision,
        approver_id=approver.employee_id,
        approver_name=approver.full_name,
        approver_role=approver.role,
        decision_comment=approval.comment,
        decided_at=decided_at,
        approved_at=approval.approved_at,
        policy_version=approval.approval_policy_version,
        is_pending=approval.decision == ApprovalDecision.PENDING.value,
    )


def decide_request(
    db: Session,
    request_identifier: str,
    *,
    actor_employee_id: str,
    decision: ApprovalDecision,
    comment: str | None = None,
) -> ApprovalDecisionResult:
    """Atomically approve or reject a ``PENDING_APPROVAL`` request.

    Enforces exact assigned approver identity, active status, required role,
    no self-approval/rejection, valid state transitions, and atomic SQL
    conditional updates so conflicting concurrent decisions cannot both succeed.
    """
    if decision not in {ApprovalDecision.APPROVED, ApprovalDecision.REJECTED}:
        raise ApprovalError(
            f"Unsupported human decision: '{decision}'.",
            status_code=422,
            error_code="invalid_decision",
        )

    is_approve = decision == ApprovalDecision.APPROVED
    target_state = WorkflowState.APPROVED if is_approve else WorkflowState.REJECTED
    cleaned_comment = _validate_comment(comment, is_approve=is_approve)

    # 1–3. Resolve and verify actor is an active employee in the directory.
    actor = require_active_employee(db, actor_employee_id)

    # 4. Load request.
    request = find_request(db, request_identifier)
    if request is None:
        raise RequestNotFoundError(request_identifier)

    requester = db.get(Employee, request.employee_id)
    approval = _get_latest_approval(db, request.id)
    assigned_approver = (
        db.get(Employee, approval.approver_employee_id) if approval is not None else None
    )
    assigned_code = assigned_approver.employee_id if assigned_approver else None

    # 5. Require existing approval record belonging to this request.
    if approval is None or assigned_approver is None:
        reason = (
            f"Request '{request.request_id}' has no pending approval assignment "
            f"(current status: '{request.status}')."
        )
        _record_denial_audit(
            db,
            is_approve=is_approve,
            actor_id=actor.employee_id,
            request=request,
            approval=approval,
            assigned_approver_code=assigned_code,
            error_code="no_pending_approval",
            reason=reason,
        )
        status_code = (
            409
            if request.status
            in {
                WorkflowState.APPROVED.value,
                WorkflowState.REJECTED.value,
                WorkflowState.COMPLETED.value,
            }
            else 409
        )
        raise ApprovalError(reason, status_code=status_code, error_code="no_pending_approval")

    # 6. Check requester self-approval/self-rejection prohibition.
    if requester is not None:
        try:
            ensure_not_self_approval(requester, actor)
        except SelfApprovalError as exc:
            _record_denial_audit(
                db,
                is_approve=is_approve,
                actor_id=actor.employee_id,
                request=request,
                approval=approval,
                assigned_approver_code=assigned_code,
                error_code="self_approval_forbidden",
                reason=exc.message,
            )
            raise ApprovalError(
                exc.message,
                status_code=403,
                error_code="self_approval_forbidden",
            ) from exc

    # 7. Exact assigned approver check (role alone is NEVER sufficient!).
    if actor.id != approval.approver_employee_id or actor.employee_id != assigned_code:
        reason = (
            f"Employee '{actor.employee_id}' is not the assigned approver "
            f"('{assigned_code}') for request '{request.request_id}'."
        )
        _record_denial_audit(
            db,
            is_approve=is_approve,
            actor_id=actor.employee_id,
            request=request,
            approval=approval,
            assigned_approver_code=assigned_code,
            error_code="not_assigned_approver",
            reason=reason,
        )
        raise ApprovalError(reason, status_code=403, error_code="not_assigned_approver")

    # 8. Role check against persisted policy requirement.
    try:
        require_role(actor, approval.required_role)
    except (InactiveEmployeeError, UnauthorizedRoleError) as exc:
        _record_denial_audit(
            db,
            is_approve=is_approve,
            actor_id=actor.employee_id,
            request=request,
            approval=approval,
            assigned_approver_code=assigned_code,
            error_code=exc.error_code,
            reason=exc.message,
        )
        raise ApprovalError(exc.message, status_code=403, error_code=exc.error_code) from exc

    # 9. Verify request state and pending decision (prevent overwrite/reversal).
    if approval.decision != ApprovalDecision.PENDING.value:
        reason = (
            f"Approval '{approval.id}' for request '{request.request_id}' has already "
            f"been decided as '{approval.decision}'."
        )
        _record_denial_audit(
            db,
            is_approve=is_approve,
            actor_id=actor.employee_id,
            request=request,
            approval=approval,
            assigned_approver_code=assigned_code,
            error_code="decision_conflict",
            reason=reason,
        )
        raise ApprovalError(reason, status_code=409, error_code="decision_conflict")

    if request.status != WorkflowState.PENDING_APPROVAL.value or not validate_state_transition(
        request.status, target_state
    ):
        reason = (
            f"Request '{request.request_id}' in status '{request.status}' "
            f"cannot transition to '{target_state.value}'."
        )
        _record_denial_audit(
            db,
            is_approve=is_approve,
            actor_id=actor.employee_id,
            request=request,
            approval=approval,
            assigned_approver_code=assigned_code,
            error_code="invalid_decision_state",
            reason=reason,
        )
        raise ApprovalError(reason, status_code=409, error_code="invalid_decision_state")

    decided_at = datetime.now(timezone.utc)
    previous_request_status = request.status
    previous_decision = approval.decision
    final_comment = cleaned_comment if cleaned_comment is not None else approval.comment

    try:
        if is_approve:
            record_audit_event(
                db,
                action=AuditAction.HUMAN_APPROVAL_STARTED,
                actor_id=actor.employee_id,
                request_db_id=request.id,
                previous_status=previous_request_status,
                new_status=previous_request_status,
                details={
                    "request_id": request.request_id,
                    "approval_id": approval.id,
                    "assigned_approver_id": assigned_code,
                },
            )

        # Atomic conditional UPDATE on approvals row.
        app_update = (
            update(Approval)
            .where(
                Approval.id == approval.id,
                Approval.request_id == request.id,
                Approval.approver_employee_id == actor.id,
                Approval.decision == ApprovalDecision.PENDING.value,
            )
            .values(
                decision=decision.value,
                comment=final_comment,
                approved_at=decided_at if is_approve else None,
            )
        )
        app_result = db.execute(app_update)
        if app_result.rowcount != 1:
            db.rollback()
            raise ApprovalError(
                f"Concurrent decision conflict: approval '{approval.id}' is no longer pending.",
                status_code=409,
                error_code="decision_conflict",
            )

        # Atomic conditional UPDATE on requests row.
        req_update = (
            update(Request)
            .where(
                Request.id == request.id,
                Request.status == WorkflowState.PENDING_APPROVAL.value,
            )
            .values(status=target_state.value, updated_at=decided_at)
        )
        req_result = db.execute(req_update)
        if req_result.rowcount != 1:
            db.rollback()
            raise ApprovalError(
                f"Concurrent state conflict: request '{request.request_id}' is no longer PENDING_APPROVAL.",
                status_code=409,
                error_code="decision_conflict",
            )

        # Persist exact decided_at metadata on extraction JSON (keeps approved_at=NULL on rejection).
        extraction = get_request_extraction(db, request.id)
        if extraction is not None:
            updated_data = dict(extraction.extracted_data or {})
            updated_data["approval_decision"] = {
                "approval_id": approval.id,
                "decision": decision.value,
                "approver_id": actor.employee_id,
                "approver_name": actor.full_name,
                "approver_role": actor.role,
                "decision_comment": final_comment,
                "decided_at": decided_at.isoformat(),
                "approved_at": decided_at.isoformat() if is_approve else None,
                "policy_version": approval.approval_policy_version,
            }
            extraction.extracted_data = updated_data

        # Append authoritative decision audit event.
        record_audit_event(
            db,
            action=AuditAction.REQUEST_APPROVED if is_approve else AuditAction.REQUEST_REJECTED,
            actor_id=actor.employee_id,
            request_db_id=request.id,
            previous_status=previous_request_status,
            new_status=target_state,
            details={
                "request_id": request.request_id,
                "approval_id": approval.id,
                "actor_employee_id": actor.employee_id,
                "assigned_approver_id": assigned_code,
                "previous_status": previous_request_status,
                "new_status": target_state.value,
                "previous_decision": previous_decision,
                "new_decision": decision.value,
                "decision_comment": final_comment,
                "decided_at": decided_at.isoformat(),
                "policy_version": approval.approval_policy_version,
                "external_action_executed": False,
            },
        )

        db.commit()
        db.refresh(request)
        db.refresh(approval)

        return ApprovalDecisionResult(
            request=request,
            approval=approval,
            approver=actor,
            decided_at=decided_at,
            decision_comment=final_comment,
        )
    except ApprovalError:
        db.rollback()
        raise
    except OperationalError as exc:
        db.rollback()
        if "locked" in str(exc).lower() or "busy" in str(exc).lower():
            raise ApprovalError(
                "Concurrent database write conflict while recording decision; please retry.",
                status_code=409,
                error_code="decision_conflict",
            ) from exc
        raise
    except Exception:
        db.rollback()
        logger.exception("Unexpected error recording decision for request '%s'.", request.request_id)
        raise


def list_my_pending_approvals(
    db: Session,
    *,
    current_employee: Employee,
    page: int = 1,
    page_size: int = 20,
) -> PendingApprovalQueueResponse:
    """Return paginated pending approvals assigned strictly to ``current_employee``."""
    base_filters = (
        Approval.approver_employee_id == current_employee.id,
        Approval.decision == ApprovalDecision.PENDING.value,
        Request.status == WorkflowState.PENDING_APPROVAL.value,
    )
    total = int(
        db.scalar(
            select(func.count(Approval.id))
            .join(Request, Approval.request_id == Request.id)
            .where(*base_filters)
        )
        or 0
    )

    stmt = (
        select(Approval)
        .join(Request, Approval.request_id == Request.id)
        .options(
            selectinload(Approval.request).selectinload(Request.employee),
            selectinload(Approval.request).selectinload(Request.extractions),
        )
        .where(*base_filters)
        .order_by(Approval.created_at.asc(), Approval.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = db.scalars(stmt).all()

    items: list[PendingApprovalQueueItem] = []
    for approval in rows:
        req = approval.request
        latest_ext = (
            sorted(req.extractions, key=lambda x: x.created_at, reverse=True)[0]
            if req.extractions
            else None
        )
        ext_data = latest_ext.extracted_data if latest_ext else {}
        policy_decision = (ext_data or {}).get("policy_decision") or {}
        items.append(
            PendingApprovalQueueItem(
                approval_id=approval.id,
                request_id=req.request_id,
                category=req.category,
                status=req.status,
                submitter=EmployeeSummary.model_validate(req.employee),
                submitted_at=req.created_at,
                assigned_at=approval.created_at,
                required_role=approval.required_role,
                policy_version=approval.approval_policy_version,
                policy_reason=policy_decision.get("decision_reason") or approval.comment,
                amount_text=(ext_data or {}).get("amount_text"),
                amount=latest_ext.amount if latest_ext else None,
                currency=latest_ext.currency if latest_ext else None,
                extraction_summary=_build_extraction_summary(latest_ext),
            )
        )

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PendingApprovalQueueResponse(
        approver_id=current_employee.employee_id,
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def list_my_approval_history(
    db: Session,
    *,
    current_employee: Employee,
    page: int = 1,
    page_size: int = 20,
) -> ApprovalHistoryResponse:
    """Return paginated past human decisions made strictly by ``current_employee``."""
    base_filters = (
        Approval.approver_employee_id == current_employee.id,
        Approval.decision.in_(
            [ApprovalDecision.APPROVED.value, ApprovalDecision.REJECTED.value]
        ),
    )
    total = int(
        db.scalar(select(func.count(Approval.id)).where(*base_filters)) or 0
    )

    stmt = (
        select(Approval)
        .join(Request, Approval.request_id == Request.id)
        .options(
            selectinload(Approval.request).selectinload(Request.employee),
            selectinload(Approval.request).selectinload(Request.extractions),
        )
        .where(*base_filters)
        .order_by(Approval.created_at.desc(), Approval.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = db.scalars(stmt).all()

    items: list[ApprovalHistoryItem] = []
    for approval in rows:
        req = approval.request
        latest_ext = (
            sorted(req.extractions, key=lambda x: x.created_at, reverse=True)[0]
            if req.extractions
            else None
        )
        ext_data = latest_ext.extracted_data if latest_ext else {}
        decision_meta = (ext_data or {}).get("approval_decision") or {}
        decided_at = approval.approved_at or _parse_iso_datetime(decision_meta.get("decided_at"))
        items.append(
            ApprovalHistoryItem(
                approval_id=approval.id,
                request_id=req.request_id,
                category=req.category,
                request_status=req.status,
                decision=approval.decision,
                decision_comment=approval.comment,
                decided_at=decided_at,
                approved_at=approval.approved_at,
                policy_version=approval.approval_policy_version,
                submitter_employee_id=req.employee.employee_id,
                submitter_name=req.employee.full_name,
                amount_text=(ext_data or {}).get("amount_text"),
                amount=latest_ext.amount if latest_ext else None,
                currency=latest_ext.currency if latest_ext else None,
            )
        )

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return ApprovalHistoryResponse(
        approver_id=current_employee.employee_id,
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
