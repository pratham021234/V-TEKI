"""Deterministic approver selection and routing orchestration (Stage 4).

Responsibilities are deliberately separated from ``policy_engine.py``:
- ``policy_engine.py`` decides WHICH role is required and whether policy allows routing.
- ``approval_router.py`` selects an eligible, active, non-self human approver
  from the employee directory, persists the pending assignment in ``approvals``,
  transitions valid requests to ``PENDING_APPROVAL``, and writes audit events.

This module NEVER approves, rejects, or executes requests.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import ensure_not_self_approval, require_role
from app.core.states import (
    ApprovalDecision,
    EmployeeRole,
    WorkflowState,
    validate_state_transition,
)
from app.models.approval import Approval
from app.models.employee import Employee
from app.models.extraction import RequestExtraction
from app.models.request import Request
from app.services.audit_service import AuditAction, record_audit_event
from app.services.policy_engine import (
    PolicyDecisionStatus,
    PolicyEvaluationResult,
    evaluate_policy,
    load_and_validate_policy,
)
from app.services.request_processor import (
    RequestNotFoundError,
    find_request,
    get_request_extraction,
)

logger = logging.getLogger(__name__)


class RoutingError(Exception):
    """Domain exception carrying an explicit HTTP status code for routing failures."""

    def __init__(self, message: str, *, status_code: int, error_code: str) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class InvalidRoutingStateError(RoutingError):
    """Raised when policy evaluation is invalid for the request's current state."""

    def __init__(self, request_id: str, current_status: str, detail: str | None = None) -> None:
        msg = detail or f"Request '{request_id}' in status '{current_status}' cannot be routed."
        super().__init__(msg, status_code=409, error_code="invalid_routing_state")


@dataclass(frozen=True)
class ApproverSelection:
    """Result of selecting an eligible human approver from the directory."""

    assigned: bool
    approver: Employee | None
    required_role: str
    selection_strategy: str
    reason: str
    pending_load: int | None = None


@dataclass(frozen=True)
class RoutedPolicyResult:
    """Full result returned by ``evaluate_and_route_request``."""

    request: Request
    approval: Approval | None
    policy_decision: dict[str, Any]
    already_routed: bool
    reevaluated: bool


def _get_pending_approval(db: Session, request_db_id: str) -> Approval | None:
    stmt = (
        select(Approval)
        .where(
            Approval.request_id == request_db_id,
            Approval.decision == ApprovalDecision.PENDING.value,
        )
        .order_by(Approval.created_at.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def select_eligible_approver(
    db: Session,
    *,
    requester: Employee,
    required_role: str,
) -> ApproverSelection:
    """Deterministically select an active, non-self employee holding ``required_role``.

    Strategies:
    - ``manager``: requester's direct manager ONLY (must exist, be active, not
      the requester, and hold the ``manager`` role). Never invents a manager.
    - ``finance_approver`` / ``it_admin``: active role holders excluding the
      requester, ranked by fewest currently assigned ``pending`` approvals with
      ``employee_id`` ascending as the stable tie-breaker.
    """
    if required_role == EmployeeRole.MANAGER.value:
        if not requester.manager_id:
            return ApproverSelection(
                assigned=False,
                approver=None,
                required_role=required_role,
                selection_strategy="direct_manager",
                reason=(
                    f"Requester '{requester.employee_id}' has no direct manager assigned "
                    "in the employee directory."
                ),
            )

        manager = db.get(Employee, requester.manager_id)
        if manager is None:
            return ApproverSelection(
                assigned=False,
                approver=None,
                required_role=required_role,
                selection_strategy="direct_manager",
                reason=(
                    f"Direct manager record for requester '{requester.employee_id}' "
                    "could not be found."
                ),
            )

        if manager.id == requester.id or manager.employee_id == requester.employee_id:
            return ApproverSelection(
                assigned=False,
                approver=None,
                required_role=required_role,
                selection_strategy="direct_manager",
                reason=(
                    f"Self-approval is forbidden: requester '{requester.employee_id}' "
                    "cannot be assigned as their own manager approver."
                ),
            )

        if not manager.is_active:
            return ApproverSelection(
                assigned=False,
                approver=None,
                required_role=required_role,
                selection_strategy="direct_manager",
                reason=(
                    f"Direct manager '{manager.employee_id}' is inactive and cannot "
                    "be assigned as an approver."
                ),
            )

        if manager.role != EmployeeRole.MANAGER.value:
            return ApproverSelection(
                assigned=False,
                approver=None,
                required_role=required_role,
                selection_strategy="direct_manager",
                reason=(
                    f"Direct manager '{manager.employee_id}' has role '{manager.role}' "
                    f"instead of required role '{required_role}'."
                ),
            )

        return ApproverSelection(
            assigned=True,
            approver=manager,
            required_role=required_role,
            selection_strategy="direct_manager",
            reason=(
                f"Assigned active direct manager '{manager.employee_id}' "
                f"({manager.full_name})."
            ),
        )

    # Pool routing for specialized roles (finance_approver, it_admin).
    candidates = list(
        db.scalars(
            select(Employee)
            .where(
                Employee.role == required_role,
                Employee.is_active.is_(True),
                Employee.id != requester.id,
                Employee.employee_id != requester.employee_id,
            )
            .order_by(Employee.employee_id.asc())
        ).all()
    )
    if not candidates:
        return ApproverSelection(
            assigned=False,
            approver=None,
            required_role=required_role,
            selection_strategy="least_pending_approvals_then_employee_id",
            reason=(
                f"No active, eligible employee with role '{required_role}' "
                f"(excluding requester '{requester.employee_id}') was found."
            ),
        )

    candidate_ids = [c.id for c in candidates]
    load_rows = db.execute(
        select(Approval.approver_employee_id, func.count(Approval.id))
        .where(
            Approval.approver_employee_id.in_(candidate_ids),
            Approval.decision == ApprovalDecision.PENDING.value,
        )
        .group_by(Approval.approver_employee_id)
    ).all()
    pending_counts: dict[str, int] = {emp_id: int(cnt) for emp_id, cnt in load_rows}

    chosen = min(
        candidates,
        key=lambda emp: (pending_counts.get(emp.id, 0), emp.employee_id),
    )
    chosen_load = pending_counts.get(chosen.id, 0)
    return ApproverSelection(
        assigned=True,
        approver=chosen,
        required_role=required_role,
        selection_strategy="least_pending_approvals_then_employee_id",
        reason=(
            f"Assigned active '{required_role}' employee '{chosen.employee_id}' "
            f"({chosen.full_name}) using least-pending-approvals strategy "
            f"(pending={chosen_load})."
        ),
        pending_load=chosen_load,
    )


def _format_decision_dict(
    eval_result: PolicyEvaluationResult,
    *,
    decision: PolicyDecisionStatus,
    assigned_approver: Employee | None = None,
    selection_strategy: str | None = None,
    decision_reason: str | None = None,
    routing_status: str | None = None,
    requires_human_intervention: bool | None = None,
) -> dict[str, Any]:
    return {
        "request_id": eval_result.request_id,
        "policy_id": eval_result.policy_id,
        "policy_version": eval_result.policy_version,
        "decision": decision.value,
        "request_category": eval_result.request_category,
        "request_amount": (
            f"{eval_result.request_amount:.2f}"
            if eval_result.request_amount is not None
            else None
        ),
        "currency": eval_result.currency,
        "required_approver_role": eval_result.required_approver_role,
        "assigned_approver_id": assigned_approver.employee_id if assigned_approver else None,
        "assigned_approver_name": assigned_approver.full_name if assigned_approver else None,
        "selection_strategy": selection_strategy,
        "rule_matched": eval_result.rule_matched,
        "decision_reason": decision_reason or eval_result.decision_reason,
        "routing_status": routing_status or eval_result.routing_status,
        "requires_human_intervention": (
            eval_result.requires_human_intervention
            if requires_human_intervention is None
            else requires_human_intervention
        ),
        "decision_context": dict(eval_result.decision_context),
        "evaluated_at": eval_result.evaluated_at.isoformat(),
    }


def _persist_decision_on_extraction(
    extraction: RequestExtraction,
    decision_dict: dict[str, Any],
) -> None:
    # Create a new dict so SQLAlchemy reliably detects the JSON column mutation.
    updated_data = dict(extraction.extracted_data or {})
    updated_data["policy_decision"] = decision_dict
    extraction.extracted_data = updated_data


def evaluate_and_route_request(
    db: Session,
    request_identifier: str,
    *,
    actor_id: str | None = None,
    reevaluate: bool = False,
    policy_path: Path | None = None,
) -> RoutedPolicyResult:
    """Evaluate policy for a validated request and assign an eligible human approver.

    - Never approves, rejects, or executes requests.
    - Returns the existing pending assignment when called repeatedly with
      ``reevaluate=False`` (idempotent, no duplicate records or audit events).
    - Blocks post-routing/final states (``APPROVED``, ``REJECTED``, ``EXECUTING``,
      ``COMPLETED``, ``FAILED``, ``CANCELLED``) with HTTP 409.
    """
    request = find_request(db, request_identifier)
    if request is None:
        raise RequestNotFoundError(request_identifier)

    owner = db.get(Employee, request.employee_id)
    effective_actor = (actor_id or "").strip() or (owner.employee_id if owner else "SYSTEM")
    previous_status = request.status

    # Disallow routing requests that have already left the pre-approval phase.
    protected_states = {
        WorkflowState.APPROVED.value,
        WorkflowState.REJECTED.value,
        WorkflowState.EXECUTING.value,
        WorkflowState.COMPLETED.value,
        WorkflowState.FAILED.value,
        WorkflowState.CANCELLED.value,
    }
    if previous_status in protected_states:
        raise InvalidRoutingStateError(request.request_id, previous_status)

    if previous_status == WorkflowState.SUBMITTED.value:
        raise InvalidRoutingStateError(
            request.request_id,
            previous_status,
            detail=(
                f"Request '{request.request_id}' must complete classification and "
                "extraction before policy evaluation."
            ),
        )

    extraction = get_request_extraction(db, request.id)
    if extraction is None:
        raise InvalidRoutingStateError(
            request.request_id,
            previous_status,
            detail=(
                f"Request '{request.request_id}' has no persisted extraction record "
                "and cannot be evaluated against policy."
            ),
        )

    existing_pending = _get_pending_approval(db, request.id)

    # Idempotent return when already routed and explicit reevaluation was not requested.
    if (
        previous_status == WorkflowState.PENDING_APPROVAL.value
        and existing_pending is not None
        and not reevaluate
    ):
        existing_decision = (extraction.extracted_data or {}).get("policy_decision")
        if not isinstance(existing_decision, dict):
            approver = db.get(Employee, existing_pending.approver_employee_id)
            existing_decision = {
                "request_id": request.request_id,
                "policy_id": "WF-POLICY-DEFAULT",
                "policy_version": existing_pending.approval_policy_version,
                "decision": PolicyDecisionStatus.ROUTED.value,
                "request_category": request.category,
                "request_amount": f"{extraction.amount:.2f}" if extraction.amount is not None else None,
                "currency": extraction.currency,
                "required_approver_role": existing_pending.required_role,
                "assigned_approver_id": approver.employee_id if approver else None,
                "assigned_approver_name": approver.full_name if approver else None,
                "selection_strategy": None,
                "rule_matched": None,
                "decision_reason": existing_pending.comment or "Existing pending assignment.",
                "routing_status": "ASSIGNED",
                "requires_human_intervention": False,
                "decision_context": {},
                "evaluated_at": existing_pending.created_at.isoformat(),
            }
        return RoutedPolicyResult(
            request=request,
            approval=existing_pending,
            policy_decision=existing_decision,
            already_routed=True,
            reevaluated=False,
        )

    # Load and strictly validate policy config (fail closed on malformed policy).
    policy = load_and_validate_policy(policy_path)

    try:
        record_audit_event(
            db,
            action=AuditAction.POLICY_EVALUATION_STARTED,
            actor_id=effective_actor,
            request_db_id=request.id,
            previous_status=previous_status,
            new_status=previous_status,
            details={
                "request_id": request.request_id,
                "policy_id": policy.policy_id,
                "policy_version": policy.policy_version,
                "reevaluate": reevaluate,
            },
        )

        # Block if submitting employee is missing or inactive.
        if owner is None or not owner.is_active:
            blocked_decision = {
                "request_id": request.request_id,
                "policy_id": policy.policy_id,
                "policy_version": policy.policy_version,
                "decision": PolicyDecisionStatus.BLOCKED.value,
                "request_category": request.category,
                "request_amount": f"{extraction.amount:.2f}" if extraction.amount is not None else None,
                "currency": extraction.currency,
                "required_approver_role": None,
                "assigned_approver_id": None,
                "assigned_approver_name": None,
                "selection_strategy": None,
                "rule_matched": policy.rules.fallback.rule_id,
                "decision_reason": "Submitting employee is missing or inactive; policy routing is blocked.",
                "routing_status": PolicyDecisionStatus.BLOCKED.value,
                "requires_human_intervention": True,
                "decision_context": {},
                "evaluated_at": datetime.now(timezone.utc).isoformat(),
            }
            _persist_decision_on_extraction(extraction, blocked_decision)
            request.status = WorkflowState.NEEDS_INFO.value
            request.required_approver_role = None
            record_audit_event(
                db,
                action=AuditAction.POLICY_EVALUATION_BLOCKED,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=previous_status,
                new_status=WorkflowState.NEEDS_INFO,
                details=blocked_decision,
            )
            db.commit()
            db.refresh(request)
            db.refresh(extraction)
            return RoutedPolicyResult(
                request=request,
                approval=None,
                policy_decision=blocked_decision,
                already_routed=False,
                reevaluated=reevaluate,
            )

        eval_result = evaluate_policy(
            request_id=request.request_id,
            category=request.category,
            request_status=previous_status,
            extraction_amount=extraction.amount,
            extraction_currency=extraction.currency,
            extraction_requires_review=extraction.requires_review,
            missing_fields=list(extraction.missing_fields or []),
            extracted_data=dict(extraction.extracted_data or {}),
            policy=policy,
        )

        # Policy blocked or no matching rule -> remain/transition NEEDS_INFO.
        if eval_result.decision != PolicyDecisionStatus.ROUTED or not eval_result.required_approver_role:
            decision_dict = _format_decision_dict(eval_result, decision=eval_result.decision)
            _persist_decision_on_extraction(extraction, decision_dict)
            request.status = WorkflowState.NEEDS_INFO.value
            request.required_approver_role = None
            record_audit_event(
                db,
                action=AuditAction.POLICY_EVALUATION_BLOCKED,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=previous_status,
                new_status=WorkflowState.NEEDS_INFO,
                details=decision_dict,
            )
            db.commit()
            db.refresh(request)
            db.refresh(extraction)
            return RoutedPolicyResult(
                request=request,
                approval=None,
                policy_decision=decision_dict,
                already_routed=False,
                reevaluated=reevaluate,
            )

        # Rule matched -> begin deterministic approver routing.
        record_audit_event(
            db,
            action=AuditAction.POLICY_RULE_MATCHED,
            actor_id=effective_actor,
            request_db_id=request.id,
            previous_status=previous_status,
            new_status=previous_status,
            details={
                "request_id": request.request_id,
                "policy_id": eval_result.policy_id,
                "policy_version": eval_result.policy_version,
                "rule_matched": eval_result.rule_matched,
                "request_category": eval_result.request_category,
                "request_amount": (
                    f"{eval_result.request_amount:.2f}"
                    if eval_result.request_amount is not None
                    else None
                ),
                "currency": eval_result.currency,
                "required_approver_role": eval_result.required_approver_role,
                "decision_reason": eval_result.decision_reason,
            },
        )
        record_audit_event(
            db,
            action=AuditAction.APPROVER_ROUTING_STARTED,
            actor_id=effective_actor,
            request_db_id=request.id,
            previous_status=previous_status,
            new_status=previous_status,
            details={
                "request_id": request.request_id,
                "required_approver_role": eval_result.required_approver_role,
            },
        )

        selection = select_eligible_approver(
            db,
            requester=owner,
            required_role=eval_result.required_approver_role,
        )

        if not selection.assigned or selection.approver is None:
            decision_dict = _format_decision_dict(
                eval_result,
                decision=PolicyDecisionStatus.NO_ELIGIBLE_APPROVER,
                assigned_approver=None,
                selection_strategy=selection.selection_strategy,
                decision_reason=selection.reason,
                routing_status=PolicyDecisionStatus.NO_ELIGIBLE_APPROVER.value,
                requires_human_intervention=True,
            )
            _persist_decision_on_extraction(extraction, decision_dict)
            request.required_approver_role = eval_result.required_approver_role
            request.status = WorkflowState.NEEDS_INFO.value
            record_audit_event(
                db,
                action=AuditAction.APPROVER_ROUTING_FAILED,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=previous_status,
                new_status=WorkflowState.NEEDS_INFO,
                details=decision_dict,
            )
            record_audit_event(
                db,
                action=AuditAction.POLICY_EVALUATION_BLOCKED,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=previous_status,
                new_status=WorkflowState.NEEDS_INFO,
                details={
                    "request_id": request.request_id,
                    "decision": PolicyDecisionStatus.NO_ELIGIBLE_APPROVER.value,
                    "required_approver_role": eval_result.required_approver_role,
                    "reason": selection.reason,
                },
            )
            db.commit()
            db.refresh(request)
            db.refresh(extraction)
            return RoutedPolicyResult(
                request=request,
                approval=None,
                policy_decision=decision_dict,
                already_routed=False,
                reevaluated=reevaluate,
            )

        # Defense-in-depth checks using centralized Stage 1 security helpers.
        approver = selection.approver
        ensure_not_self_approval(owner, approver)
        require_role(approver, eval_result.required_approver_role)

        # Validate state transition into PENDING_APPROVAL.
        if previous_status != WorkflowState.PENDING_APPROVAL.value and not validate_state_transition(
            previous_status, WorkflowState.PENDING_APPROVAL
        ):
            raise InvalidRoutingStateError(request.request_id, previous_status)

        # Create pending assignment row (never marked approved!).
        if existing_pending is not None:
            approval_row = existing_pending
            approval_row.approver_employee_id = approver.id
            approval_row.required_role = eval_result.required_approver_role
            approval_row.decision = ApprovalDecision.PENDING.value
            approval_row.comment = eval_result.decision_reason
            approval_row.approval_policy_version = eval_result.policy_version
            approval_row.approved_at = None
        else:
            approval_row = Approval(
                request_id=request.id,
                approver_employee_id=approver.id,
                required_role=eval_result.required_approver_role,
                decision=ApprovalDecision.PENDING.value,
                comment=eval_result.decision_reason,
                approval_policy_version=eval_result.policy_version,
                approved_at=None,
            )
            db.add(approval_row)

        decision_dict = _format_decision_dict(
            eval_result,
            decision=PolicyDecisionStatus.ROUTED,
            assigned_approver=approver,
            selection_strategy=selection.selection_strategy,
            routing_status="ASSIGNED",
            requires_human_intervention=False,
        )
        _persist_decision_on_extraction(extraction, decision_dict)

        request.required_approver_role = eval_result.required_approver_role
        request.status = WorkflowState.PENDING_APPROVAL.value

        record_audit_event(
            db,
            action=AuditAction.APPROVER_ASSIGNED,
            actor_id=effective_actor,
            request_db_id=request.id,
            previous_status=previous_status,
            new_status=WorkflowState.PENDING_APPROVAL,
            details={
                "request_id": request.request_id,
                "required_approver_role": eval_result.required_approver_role,
                "assigned_approver_id": approver.employee_id,
                "assigned_approver_name": approver.full_name,
                "selection_strategy": selection.selection_strategy,
                "pending_load_at_assignment": selection.pending_load,
                "human_approval_granted": False,
            },
        )
        record_audit_event(
            db,
            action=AuditAction.POLICY_EVALUATION_COMPLETED,
            actor_id=effective_actor,
            request_db_id=request.id,
            previous_status=previous_status,
            new_status=WorkflowState.PENDING_APPROVAL,
            details={
                **decision_dict,
                "human_approval_granted": False,
            },
        )

        db.commit()
        db.refresh(request)
        db.refresh(approval_row)
        db.refresh(extraction)

        return RoutedPolicyResult(
            request=request,
            approval=approval_row,
            policy_decision=decision_dict,
            already_routed=False,
            reevaluated=existing_pending is not None and reevaluate,
        )
    except (RoutingError, RequestNotFoundError):
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("Policy evaluation/routing failed for request '%s'.", request.request_id)
        raise
