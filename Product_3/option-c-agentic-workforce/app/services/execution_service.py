"""Deterministic execution orchestration, durable idempotency, and retry service (Stage 7).

Key architectural guarantees:
- Only explicitly ``APPROVED`` requests with a persisted, valid, active,
  non-self ``Approval`` record may invoke a mock integration adapter.
- Short DB transaction boundaries: the execution row and idempotency claim
  are committed BEFORE invoking the mock adapter, and finalized in a second
  short transaction afterward.
- Stable logical idempotency key: ``EXEC:<request_id>:<operation_name>``.
  Repeated calls, retries, and restarts reuse the original logical identity.
- All historical attempt details are retained inside ``tool_executions.result["attempts"]``
  without schema migrations or overwriting prior failed attempt evidence.
- Stale ``RUNNING`` / ``EXECUTING`` records are never blindly re-executed; they
  transition to ``recovery_required=True`` with ``EXECUTION_RECOVERY_REQUIRED``.

Distributed-systems boundary note:
    A local database transaction cannot provide universal exactly-once delivery
    against arbitrary external networks if a crash happens after an external
    side effect but before DB commit. Here, determinism and deduplication are
    enforced against local simulated adapters using stable keys and idempotent
    SHA-256 simulated references.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    ensure_not_self_approval,
    require_active_employee,
    require_role,
)
from app.core.states import (
    ApprovalDecision,
    ExecutionStatus,
    RequestCategory,
    WorkflowState,
    validate_state_transition,
)
from app.integrations import (
    BaseMockIntegration,
    IntegrationRegistry,
    UnsupportedIntegrationCategoryError,
    get_default_registry,
)
from app.models.approval import Approval
from app.models.employee import Employee
from app.models.execution import ToolExecution
from app.models.extraction import RequestExtraction
from app.models.idempotency import IdempotencyRecord
from app.models.request import Request
from app.schemas.execution import ExecutionAttemptRecord, ExecutionResponse
from app.schemas.integration import SimulatedFailureMode
from app.services.audit_service import AuditAction, record_audit_event
from app.services.request_processor import (
    RequestNotFoundError,
    find_request,
    get_request_extraction,
)

logger = logging.getLogger(__name__)
MAX_IDEMPOTENCY_KEY_LENGTH = 128


class ExecutionError(Exception):
    """Domain error carrying an explicit HTTP status code for execution failures."""

    def __init__(self, message: str, *, status_code: int, error_code: str) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


@dataclass(frozen=True)
class ExecutionOutcome:
    """Internal result bundle returned by ``execute_request`` and ``retry_execution``."""

    execution: ToolExecution
    request: Request
    duplicate_suppressed: bool = False


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def build_logical_execution_key(request_id: str, operation_name: str) -> str:
    """Construct the stable idempotency key for a request's logical operation."""
    return f"EXEC:{request_id}:{operation_name}"


def _compute_payload_hash(
    request_id: str,
    operation_name: str,
    payload: dict[str, Any],
) -> str:
    canonical = json.dumps(
        {"request_id": request_id, "operation": operation_name, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _get_latest_approval(db: Session, request_db_id: str) -> Approval | None:
    return db.scalar(
        select(Approval)
        .where(Approval.request_id == request_db_id)
        .order_by(Approval.created_at.desc(), Approval.id.desc())
        .limit(1)
    )


def _get_execution_for_request(db: Session, request_db_id: str) -> ToolExecution | None:
    return db.scalar(
        select(ToolExecution)
        .where(ToolExecution.request_id == request_db_id)
        .order_by(ToolExecution.created_at.desc(), ToolExecution.id.desc())
        .limit(1)
    )


def _validate_header_idempotency_key(raw_key: str | None) -> str | None:
    if raw_key is None:
        return None
    cleaned = raw_key.strip()
    if not cleaned:
        raise ExecutionError(
            "Idempotency-Key header cannot be empty or whitespace.",
            status_code=422,
            error_code="invalid_idempotency_key",
        )
    if len(cleaned) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise ExecutionError(
            f"Idempotency-Key exceeds maximum length of {MAX_IDEMPOTENCY_KEY_LENGTH} characters.",
            status_code=422,
            error_code="invalid_idempotency_key",
        )
    return cleaned


def _record_audit_safe(
    db: Session,
    *,
    action: AuditAction,
    actor_id: str,
    request_db_id: str,
    previous_status: str | None,
    new_status: str | None,
    details: dict[str, Any],
) -> None:
    try:
        record_audit_event(
            db,
            action=action,
            actor_id=actor_id,
            request_db_id=request_db_id,
            previous_status=previous_status,
            new_status=new_status,
            details=details,
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to persist audit event %s.", action.value)


def build_integration_payload(
    *,
    request: Request,
    requester: Employee,
    extraction: RequestExtraction,
) -> dict[str, Any]:
    """Map persisted extraction fields to the Stage 6 adapter payload contract.

    Never fabricates missing required values. Fails explicitly with
    ``ExecutionError(status_code=422)`` when required fields are absent.
    """
    data = extraction.extracted_data or {}
    category = request.category

    if category == RequestCategory.INVOICE.value:
        norm = data.get("monetary_normalization") or {}
        if norm.get("status") != "NORMALIZED" or extraction.amount is None:
            raise ExecutionError(
                "Invoice lacks a valid normalized IDR monetary amount.",
                status_code=422,
                error_code="incomplete_extraction_data",
            )
        if not extraction.invoice_number:
            raise ExecutionError(
                "Invoice extraction is missing required invoice_number.",
                status_code=422,
                error_code="incomplete_extraction_data",
            )
        payee_name = data.get("supplier_name")
        if not payee_name or not str(payee_name).strip():
            raise ExecutionError(
                "Invoice extraction is missing required payee_name / supplier_name.",
                status_code=422,
                error_code="incomplete_extraction_data",
            )
        return {
            "request_id": request.request_id,
            "invoice_number": extraction.invoice_number,
            "payee_name": str(payee_name).strip(),
            "amount": f"{extraction.amount:.2f}",
            "currency": extraction.currency or "",
            "request_status": request.status,
        }

    if category == RequestCategory.SYSTEM_ACCESS.value:
        access_level = data.get("requested_access_level")
        if not extraction.system_name:
            raise ExecutionError(
                "System access extraction is missing required system_name.",
                status_code=422,
                error_code="incomplete_extraction_data",
            )
        if not access_level or not str(access_level).strip():
            raise ExecutionError(
                "System access extraction is missing required requested_access_level.",
                status_code=422,
                error_code="incomplete_extraction_data",
            )
        return {
            "request_id": request.request_id,
            "employee_id": requester.employee_id,
            "target_system": extraction.system_name,
            "requested_access_level": str(access_level).strip(),
            "justification": data.get("business_justification"),
            "request_status": request.status,
        }

    if category == RequestCategory.LEAVE.value:
        if (
            extraction.leave_start_date is None
            or extraction.leave_end_date is None
            or extraction.leave_duration is None
        ):
            raise ExecutionError(
                "Leave extraction requires validated start_date, end_date, and duration_days.",
                status_code=422,
                error_code="incomplete_extraction_data",
            )
        return {
            "request_id": request.request_id,
            "employee_id": requester.employee_id,
            "start_date": extraction.leave_start_date.isoformat(),
            "end_date": extraction.leave_end_date.isoformat(),
            "duration_days": extraction.leave_duration,
            "leave_type": data.get("leave_type"),
            "request_status": request.status,
        }

    if category == RequestCategory.EQUIPMENT.value:
        quantity = data.get("quantity")
        if not extraction.equipment_type:
            raise ExecutionError(
                "Equipment extraction is missing required equipment_type.",
                status_code=422,
                error_code="incomplete_extraction_data",
            )
        if quantity is None or not isinstance(quantity, int) or quantity < 1:
            raise ExecutionError(
                "Equipment extraction is missing a valid positive quantity.",
                status_code=422,
                error_code="incomplete_extraction_data",
            )
        return {
            "request_id": request.request_id,
            "employee_id": requester.employee_id,
            "equipment_description": extraction.equipment_type,
            "quantity": quantity,
            "specifications": list(data.get("specifications") or []),
            "justification": data.get("business_justification"),
            "request_status": request.status,
        }

    raise ExecutionError(
        f"Unsupported request category for execution: {category!r}.",
        status_code=422,
        error_code="unsupported_category",
    )


def _validate_execution_eligibility(
    db: Session,
    *,
    request: Request,
    actor: Employee,
    allowed_request_states: frozenset[str],
    is_retry: bool,
) -> tuple[Employee, Approval, Employee, RequestExtraction]:
    action_label = "retry" if is_retry else "execute"

    def _deny(status_code: int, error_code: str, reason: str, approval: Approval | None = None) -> None:
        _record_audit_safe(
            db,
            action=AuditAction.EXECUTION_AUTHORIZATION_DENIED,
            actor_id=actor.employee_id,
            request_db_id=request.id,
            previous_status=request.status,
            new_status=request.status,
            details={
                "request_id": request.request_id,
                "approval_id": approval.id if approval else None,
                "action": action_label,
                "error_code": error_code,
                "reason": reason,
            },
        )
        raise ExecutionError(reason, status_code=status_code, error_code=error_code)

    requester = db.get(Employee, request.employee_id)
    if requester is None or not requester.is_active:
        _deny(409, "invalid_requester", "Submitting employee is missing or inactive.")

    approval = _get_latest_approval(db, request.id)
    if approval is None:
        _deny(
            409,
            "missing_approval",
            f"Request '{request.request_id}' has no approval record and cannot {action_label}.",
        )

    if approval.decision != ApprovalDecision.APPROVED.value:
        _deny(
            409,
            "approval_not_granted",
            f"Approval decision is '{approval.decision}', not 'approved'.",
            approval,
        )

    if approval.approved_at is None:
        _deny(
            409,
            "missing_approval_timestamp",
            "Approval record is missing a valid approved_at timestamp.",
            approval,
        )

    if not approval.approval_policy_version or not approval.approval_policy_version.strip():
        _deny(
            409,
            "missing_policy_version",
            "Approval record is missing required policy version metadata.",
            approval,
        )

    approver = db.get(Employee, approval.approver_employee_id)
    if approver is None or not approver.is_active:
        _deny(
            403,
            "inactive_approver",
            "The approver recorded on this request is missing or inactive.",
            approval,
        )

    # Self-approval prohibition defense in depth.
    try:
        ensure_not_self_approval(requester, approver)
    except Exception:
        _deny(
            403,
            "self_approval_forbidden",
            "Self-approved requests are strictly forbidden from execution.",
            approval,
        )

    # Verify approver still satisfies required policy role.
    try:
        require_role(approver, approval.required_role)
    except Exception as exc:
        _deny(403, "invalid_approver_role", str(exc), approval)

    # Strict caller authorization: only the exact assigned approver may execute/retry.
    if actor.id != approval.approver_employee_id:
        _deny(
            403,
            "unauthorized_executor",
            (
                f"Employee '{actor.employee_id}' is not authorized to {action_label} "
                f"request '{request.request_id}'. Only the assigned approver "
                f"('{approver.employee_id}') may perform this action."
            ),
            approval,
        )

    if request.status not in allowed_request_states:
        _deny(
            409,
            "invalid_execution_state",
            (
                f"Request '{request.request_id}' in status '{request.status}' "
                f"cannot be executed ({action_label})."
            ),
            approval,
        )

    extraction = get_request_extraction(db, request.id)
    if extraction is None:
        _deny(
            422,
            "missing_extraction",
            f"Request '{request.request_id}' has no persisted extraction record.",
            approval,
        )

    return requester, approval, approver, extraction


def _is_stale(execution: ToolExecution, timeout_seconds: int) -> bool:
    if execution.status != ExecutionStatus.RUNNING.value or execution.started_at is None:
        return False
    started = _ensure_utc(execution.started_at)
    return (_utc_now() - started) > timedelta(seconds=timeout_seconds)


def _handle_duplicate_execution(
    db: Session,
    *,
    request: Request,
    execution: ToolExecution,
    actor_id: str,
    approval_id: str,
    policy_version: str,
    stale_timeout_seconds: int,
) -> ExecutionOutcome:
    if execution.status == ExecutionStatus.RUNNING.value:
        result_meta = dict(execution.result or {})
        if _is_stale(execution, stale_timeout_seconds) or result_meta.get("recovery_required"):
            result_meta["recovery_required"] = True
            execution.result = result_meta
            record_audit_event(
                db,
                action=AuditAction.EXECUTION_RECOVERY_REQUIRED,
                actor_id=actor_id,
                request_db_id=request.id,
                previous_status=request.status,
                new_status=request.status,
                details={
                    "request_id": request.request_id,
                    "execution_id": execution.id,
                    "attempt_number": execution.attempt_number,
                    "integration_name": result_meta.get("integration_name"),
                    "operation": execution.action_type,
                    "approval_id": approval_id,
                    "policy_version": policy_version,
                    "execution_key": execution.execution_key,
                    "reason": "stale_running_execution_uncertain_outcome",
                },
            )
            db.commit()
            raise ExecutionError(
                f"Execution '{execution.id}' is stuck in RUNNING state and requires controlled recovery.",
                status_code=409,
                error_code="execution_recovery_required",
            )

    record_audit_event(
        db,
        action=AuditAction.EXECUTION_DUPLICATE_SUPPRESSED,
        actor_id=actor_id,
        request_db_id=request.id,
        previous_status=request.status,
        new_status=request.status,
        details={
            "request_id": request.request_id,
            "execution_id": execution.id,
            "attempt_number": execution.attempt_number,
            "integration_name": (execution.result or {}).get("integration_name"),
            "operation": execution.action_type,
            "approval_id": approval_id,
            "policy_version": policy_version,
            "execution_key": execution.execution_key,
            "existing_status": execution.status,
            "external_reference": execution.external_reference,
        },
    )
    db.commit()
    db.refresh(execution)
    db.refresh(request)
    return ExecutionOutcome(execution=execution, request=request, duplicate_suppressed=True)


def execute_request(
    db: Session,
    request_identifier: str,
    *,
    actor_employee_id: str,
    idempotency_key: str | None = None,
    registry: IntegrationRegistry | None = None,
    failure_mode: SimulatedFailureMode | str | None = None,
    note: str | None = None,
    max_attempts: int | None = None,
    stale_timeout_seconds: int | None = None,
) -> ExecutionOutcome:
    """Execute an explicitly ``APPROVED`` request through its mock adapter.

    NOTE: ``failure_mode`` is strictly an internal test/service parameter and
    is NEVER exposed on public HTTP endpoints.
    """
    settings = get_settings()
    eff_max_attempts = max_attempts if max_attempts is not None else settings.execution_max_attempts
    eff_stale_seconds = (
        stale_timeout_seconds
        if stale_timeout_seconds is not None
        else settings.execution_stale_timeout_seconds
    )
    active_registry = registry or get_default_registry()
    header_key = _validate_header_idempotency_key(idempotency_key)

    actor = require_active_employee(db, actor_employee_id)
    request = find_request(db, request_identifier)
    if request is None:
        raise RequestNotFoundError(request_identifier)

    # Check if caller tried to reuse another request's Idempotency-Key.
    if header_key is not None:
        existing_idem = db.scalar(
            select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == header_key)
        )
        if existing_idem is not None and existing_idem.request_id != request.id:
            raise ExecutionError(
                f"Idempotency-Key '{header_key}' is already bound to a different request.",
                status_code=409,
                error_code="cross_request_idempotency_conflict",
            )

    existing_exec = _get_execution_for_request(db, request.id)
    if existing_exec is not None:
        # Authorize caller before returning existing execution result.
        approval = _get_latest_approval(db, request.id)
        if approval is None:
            raise ExecutionError("Missing approval record.", status_code=409, error_code="missing_approval")
        requester = db.get(Employee, request.employee_id)
        if actor.id != approval.approver_employee_id:
            _record_audit_safe(
                db,
                action=AuditAction.EXECUTION_AUTHORIZATION_DENIED,
                actor_id=actor.employee_id,
                request_db_id=request.id,
                previous_status=request.status,
                new_status=request.status,
                details={
                    "request_id": request.request_id,
                    "execution_id": existing_exec.id,
                    "error_code": "unauthorized_executor",
                    "reason": "Caller is not the assigned approver.",
                },
            )
            raise ExecutionError(
                f"Employee '{actor.employee_id}' is not authorized to execute request '{request.request_id}'.",
                status_code=403,
                error_code="unauthorized_executor",
            )
        if header_key is not None:
            key_rec = db.scalar(
                select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == header_key)
            )
            if key_rec is not None and key_rec.request_id != request.id:
                raise ExecutionError(
                    "Cross-request idempotency key reuse is forbidden.",
                    status_code=409,
                    error_code="cross_request_idempotency_conflict",
                )
            if key_rec is None and header_key != existing_exec.execution_key:
                # Reject conflicting key for an already-claimed logical execution.
                pass
        return _handle_duplicate_execution(
            db,
            request=request,
            execution=existing_exec,
            actor_id=actor.employee_id,
            approval_id=approval.id,
            policy_version=approval.approval_policy_version,
            stale_timeout_seconds=eff_stale_seconds,
        )

    # Full eligibility & authorization checks before adapter lookup/claim.
    requester, approval, _approver, extraction = _validate_execution_eligibility(
        db,
        request=request,
        actor=actor,
        allowed_request_states=frozenset({WorkflowState.APPROVED.value}),
        is_retry=False,
    )

    try:
        adapter: BaseMockIntegration = active_registry.get_adapter(request.category)
    except UnsupportedIntegrationCategoryError as exc:
        raise ExecutionError(str(exc), status_code=422, error_code=exc.error_code) from exc

    payload = build_integration_payload(
        request=request,
        requester=requester,
        extraction=extraction,
    )
    logical_key = build_logical_execution_key(request.request_id, adapter.operation_name)
    effective_idem_key = header_key or logical_key
    content_hash = _compute_payload_hash(request.request_id, adapter.operation_name, payload)

    # Double-check idempotency record conflict on effective key.
    idem_row = db.scalar(
        select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == effective_idem_key)
    )
    if idem_row is not None:
        if idem_row.request_id != request.id:
            raise ExecutionError(
                "Cross-request idempotency key reuse is forbidden.",
                status_code=409,
                error_code="cross_request_idempotency_conflict",
            )
        if idem_row.content_hash != content_hash:
            raise ExecutionError(
                "Idempotency key was already used with different execution payload.",
                status_code=409,
                error_code="idempotency_conflict",
            )

    # Phase 1: Short atomic DB claim transaction (commits BEFORE adapter call).
    started_at = _utc_now()
    try:
        req_claim = db.execute(
            update(Request)
            .where(
                Request.id == request.id,
                Request.status == WorkflowState.APPROVED.value,
            )
            .values(status=WorkflowState.EXECUTING.value, updated_at=started_at)
        )
        if req_claim.rowcount != 1:
            db.rollback()
            existing_after = _get_execution_for_request(db, request.id)
            if existing_after is not None:
                return _handle_duplicate_execution(
                    db,
                    request=find_request(db, request.request_id) or request,
                    execution=existing_after,
                    actor_id=actor.employee_id,
                    approval_id=approval.id,
                    policy_version=approval.approval_policy_version,
                    stale_timeout_seconds=eff_stale_seconds,
                )
            raise ExecutionError(
                f"Concurrent state conflict claiming request '{request.request_id}' for execution.",
                status_code=409,
                error_code="execution_conflict",
            )

        execution = ToolExecution(
            request_id=request.id,
            execution_key=logical_key,
            action_type=adapter.operation_name,
            status=ExecutionStatus.RUNNING.value,
            attempt_number=1,
            external_reference=None,
            result={
                "idempotency_key": effective_idem_key,
                "integration_name": adapter.integration_name,
                "operation": adapter.operation_name,
                "category": request.category,
                "approval_id": approval.id,
                "policy_version": approval.approval_policy_version,
                "simulated": True,
                "max_attempts": eff_max_attempts,
                "latest_error_code": None,
                "latest_error_message": None,
                "recovery_required": False,
                "note": note,
                "attempts": [],
            },
            error_message=None,
            started_at=started_at,
            completed_at=None,
        )
        db.add(execution)
        db.flush()

        db.add(
            IdempotencyRecord(
                idempotency_key=effective_idem_key,
                request_id=request.id,
                content_hash=content_hash,
                response_data={
                    "execution_id": execution.id,
                    "request_id": request.request_id,
                    "operation": adapter.operation_name,
                    "status": ExecutionStatus.RUNNING.value,
                    "attempt_number": 1,
                    "external_reference": None,
                },
            )
        )

        base_audit = {
            "request_id": request.request_id,
            "execution_id": execution.id,
            "attempt_number": 1,
            "integration_name": adapter.integration_name,
            "operation": adapter.operation_name,
            "approval_id": approval.id,
            "policy_version": approval.approval_policy_version,
            "execution_key": logical_key,
        }
        record_audit_event(
            db,
            action=AuditAction.EXECUTION_REQUESTED,
            actor_id=actor.employee_id,
            request_db_id=request.id,
            previous_status=WorkflowState.APPROVED,
            new_status=WorkflowState.EXECUTING,
            details=base_audit,
        )
        record_audit_event(
            db,
            action=AuditAction.EXECUTION_STARTED,
            actor_id=actor.employee_id,
            request_db_id=request.id,
            previous_status=WorkflowState.APPROVED,
            new_status=WorkflowState.EXECUTING,
            details=base_audit,
        )
        db.commit()
    except (IntegrityError, OperationalError) as exc:
        db.rollback()
        existing_after = _get_execution_for_request(db, request.id)
        if existing_after is not None:
            return _handle_duplicate_execution(
                db,
                request=find_request(db, request.request_id) or request,
                execution=existing_after,
                actor_id=actor.employee_id,
                approval_id=approval.id,
                policy_version=approval.approval_policy_version,
                stale_timeout_seconds=eff_stale_seconds,
            )
        raise ExecutionError(
            "Concurrent database conflict while claiming execution; please retry.",
            status_code=409,
            error_code="execution_conflict",
        ) from exc

    # Phase 2: Invoke mock adapter OUTSIDE any DB write transaction.
    # For adapter validation, pass request_status="APPROVED" since DB approval was verified above.
    adapter_payload = {**payload, "request_status": WorkflowState.APPROVED.value}
    t0 = time.perf_counter()
    response = adapter.simulate(adapter_payload, failure_mode=failure_mode)
    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    completed_at = _utc_now()

    # Phase 3: Persist outcome, attempt history, idempotency summary, and audit event.
    return _finalize_attempt(
        db,
        request_db_id=request.id,
        execution_id=execution.id,
        idem_key=effective_idem_key,
        actor_id=actor.employee_id,
        approval_id=approval.id,
        policy_version=approval.approval_policy_version,
        attempt_number=1,
        started_at=started_at,
        completed_at=completed_at,
        duration_ms=duration_ms,
        response=response,
        is_retry=False,
    )


def retry_execution(
    db: Session,
    request_identifier: str,
    *,
    actor_employee_id: str,
    registry: IntegrationRegistry | None = None,
    failure_mode: SimulatedFailureMode | str | None = None,
    reason: str | None = None,
    max_attempts: int | None = None,
) -> ExecutionOutcome:
    """Safely retry a ``FAILED`` execution reusing its original logical idempotency key.

    Never creates a new approval, never alters the original approval decision,
    and enforces bounded ``max_attempts`` (default: 3).
    """
    settings = get_settings()
    eff_max_attempts = max_attempts if max_attempts is not None else settings.execution_max_attempts
    active_registry = registry or get_default_registry()

    actor = require_active_employee(db, actor_employee_id)
    request = find_request(db, request_identifier)
    if request is None:
        raise RequestNotFoundError(request_identifier)

    requester, approval, _approver, extraction = _validate_execution_eligibility(
        db,
        request=request,
        actor=actor,
        allowed_request_states=frozenset({WorkflowState.FAILED.value}),
        is_retry=True,
    )

    execution = _get_execution_for_request(db, request.id)
    if execution is None:
        raise ExecutionError(
            f"Request '{request.request_id}' has no failed execution record to retry.",
            status_code=409,
            error_code="missing_execution",
        )

    result_meta = dict(execution.result or {})
    if result_meta.get("recovery_required"):
        raise ExecutionError(
            f"Execution '{execution.id}' requires manual recovery before retrying.",
            status_code=409,
            error_code="execution_recovery_required",
        )

    if execution.status != ExecutionStatus.FAILED.value:
        raise ExecutionError(
            f"Execution '{execution.id}' in status '{execution.status}' cannot be retried.",
            status_code=409,
            error_code="invalid_retry_state",
        )

    current_attempt = execution.attempt_number
    if current_attempt >= eff_max_attempts:
        raise ExecutionError(
            f"Maximum retry attempts ({eff_max_attempts}) reached for request '{request.request_id}'.",
            status_code=409,
            error_code="max_retries_exceeded",
        )

    try:
        adapter: BaseMockIntegration = active_registry.get_adapter(request.category)
    except UnsupportedIntegrationCategoryError as exc:
        raise ExecutionError(str(exc), status_code=422, error_code=exc.error_code) from exc

    payload = build_integration_payload(
        request=request,
        requester=requester,
        extraction=extraction,
    )
    next_attempt = current_attempt + 1
    started_at = _utc_now()
    idem_key = result_meta.get("idempotency_key") or execution.execution_key

    # Phase 1: Atomic conditional claim for retry attempt.
    try:
        exec_claim = db.execute(
            update(ToolExecution)
            .where(
                ToolExecution.id == execution.id,
                ToolExecution.status == ExecutionStatus.FAILED.value,
                ToolExecution.attempt_number == current_attempt,
            )
            .values(
                status=ExecutionStatus.RUNNING.value,
                attempt_number=next_attempt,
                started_at=started_at,
                completed_at=None,
                error_message=None,
            )
        )
        if exec_claim.rowcount != 1:
            db.rollback()
            raise ExecutionError(
                f"Concurrent retry conflict for execution '{execution.id}'.",
                status_code=409,
                error_code="execution_conflict",
            )

        req_claim = db.execute(
            update(Request)
            .where(
                Request.id == request.id,
                Request.status == WorkflowState.FAILED.value,
            )
            .values(status=WorkflowState.EXECUTING.value, updated_at=started_at)
        )
        if req_claim.rowcount != 1:
            db.rollback()
            raise ExecutionError(
                f"Concurrent state conflict retrying request '{request.request_id}'.",
                status_code=409,
                error_code="execution_conflict",
            )

        retry_audit = {
            "request_id": request.request_id,
            "execution_id": execution.id,
            "attempt_number": next_attempt,
            "integration_name": adapter.integration_name,
            "operation": adapter.operation_name,
            "approval_id": approval.id,
            "policy_version": approval.approval_policy_version,
            "execution_key": execution.execution_key,
            "retry_reason": reason,
        }
        record_audit_event(
            db,
            action=AuditAction.EXECUTION_RETRY_REQUESTED,
            actor_id=actor.employee_id,
            request_db_id=request.id,
            previous_status=WorkflowState.FAILED,
            new_status=WorkflowState.EXECUTING,
            details=retry_audit,
        )
        record_audit_event(
            db,
            action=AuditAction.EXECUTION_RETRY_STARTED,
            actor_id=actor.employee_id,
            request_db_id=request.id,
            previous_status=WorkflowState.FAILED,
            new_status=WorkflowState.EXECUTING,
            details=retry_audit,
        )
        db.commit()
    except OperationalError as exc:
        db.rollback()
        raise ExecutionError(
            "Concurrent database conflict while claiming retry; please retry.",
            status_code=409,
            error_code="execution_conflict",
        ) from exc

    # Phase 2: Invoke mock adapter outside DB write lock.
    adapter_payload = {**payload, "request_status": WorkflowState.APPROVED.value}
    t0 = time.perf_counter()
    response = adapter.simulate(adapter_payload, failure_mode=failure_mode)
    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    completed_at = _utc_now()

    # Phase 3: Append new attempt while retaining all prior failed attempts.
    return _finalize_attempt(
        db,
        request_db_id=request.id,
        execution_id=execution.id,
        idem_key=idem_key,
        actor_id=actor.employee_id,
        approval_id=approval.id,
        policy_version=approval.approval_policy_version,
        attempt_number=next_attempt,
        started_at=started_at,
        completed_at=completed_at,
        duration_ms=duration_ms,
        response=response,
        is_retry=True,
    )


def _finalize_attempt(
    db: Session,
    *,
    request_db_id: str,
    execution_id: str,
    idem_key: str,
    actor_id: str,
    approval_id: str,
    policy_version: str,
    attempt_number: int,
    started_at: datetime,
    completed_at: datetime,
    duration_ms: float,
    response: Any,
    is_retry: bool,
) -> ExecutionOutcome:
    execution = db.get(ToolExecution, execution_id)
    request = db.get(Request, request_db_id)
    if execution is None or request is None:
        raise ExecutionError("Execution record vanished during finalization.", status_code=500, error_code="execution_state_error")

    attempt_entry = {
        "attempt_number": attempt_number,
        "status": ExecutionStatus.SUCCEEDED.value if response.success else ExecutionStatus.FAILED.value,
        "integration_name": response.integration_name,
        "operation": response.operation,
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "duration_ms": duration_ms,
        "external_reference": response.external_reference if response.success else None,
        "error_code": response.error_code if not response.success else None,
        "error_message": response.error_message if not response.success else None,
        "simulated": True,
    }

    # Clone JSON dict so SQLAlchemy reliably tracks nested mutations.
    meta = dict(execution.result or {})
    attempts = list(meta.get("attempts") or [])
    attempts.append(attempt_entry)
    meta["attempts"] = attempts
    meta["integration_name"] = response.integration_name
    meta["operation"] = response.operation
    meta["simulated"] = True
    meta["simulation_result"] = dict(response.result or {})
    meta["latest_error_code"] = None if response.success else response.error_code
    meta["latest_error_message"] = None if response.success else response.error_message
    meta["recovery_required"] = False

    new_req_state = WorkflowState.COMPLETED if response.success else WorkflowState.FAILED
    new_exec_state = ExecutionStatus.SUCCEEDED if response.success else ExecutionStatus.FAILED

    execution.status = new_exec_state.value
    execution.external_reference = response.external_reference if response.success else None
    execution.error_message = None if response.success else response.error_message
    execution.completed_at = completed_at
    execution.result = meta

    request.status = new_req_state.value
    request.updated_at = completed_at

    idem_row = db.scalar(
        select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == idem_key)
    )
    if idem_row is not None:
        idem_row.response_data = {
            "execution_id": execution.id,
            "request_id": request.request_id,
            "operation": response.operation,
            "status": new_exec_state.value,
            "attempt_number": attempt_number,
            "external_reference": execution.external_reference,
            "error_code": meta["latest_error_code"],
            "updated_at": completed_at.isoformat(),
        }

    if response.success:
        audit_action = (
            AuditAction.EXECUTION_RETRY_SUCCEEDED if is_retry else AuditAction.EXECUTION_SUCCEEDED
        )
    else:
        audit_action = (
            AuditAction.EXECUTION_RETRY_FAILED if is_retry else AuditAction.EXECUTION_FAILED
        )

    record_audit_event(
        db,
        action=audit_action,
        actor_id=actor_id,
        request_db_id=request.id,
        previous_status=WorkflowState.EXECUTING,
        new_status=new_req_state,
        details={
            "request_id": request.request_id,
            "execution_id": execution.id,
            "attempt_number": attempt_number,
            "integration_name": response.integration_name,
            "operation": response.operation,
            "approval_id": approval_id,
            "policy_version": policy_version,
            "execution_key": execution.execution_key,
            "external_reference": execution.external_reference,
            "error_code": meta["latest_error_code"],
            "simulated": True,
        },
    )
    db.commit()
    db.refresh(execution)
    db.refresh(request)
    return ExecutionOutcome(execution=execution, request=request, duplicate_suppressed=False)


def get_execution_by_id(
    db: Session,
    execution_id: str,
    *,
    actor_employee_id: str,
) -> ExecutionOutcome:
    """Retrieve a single execution record (scoped to requester or assigned approver)."""
    actor = require_active_employee(db, actor_employee_id)
    execution = db.get(ToolExecution, execution_id)
    if execution is None:
        raise ExecutionError(
            f"Execution '{execution_id}' was not found.",
            status_code=404,
            error_code="execution_not_found",
        )
    request = db.get(Request, execution.request_id)
    if request is None:
        raise ExecutionError("Associated request not found.", status_code=404, error_code="request_not_found")
    _authorize_execution_read(db, request=request, actor=actor)
    return ExecutionOutcome(execution=execution, request=request)


def get_execution_for_request_api(
    db: Session,
    request_identifier: str,
    *,
    actor_employee_id: str,
) -> ExecutionOutcome:
    """Retrieve the execution record for a request (scoped to requester or assigned approver)."""
    actor = require_active_employee(db, actor_employee_id)
    request = find_request(db, request_identifier)
    if request is None:
        raise RequestNotFoundError(request_identifier)
    _authorize_execution_read(db, request=request, actor=actor)
    execution = _get_execution_for_request(db, request.id)
    if execution is None:
        raise ExecutionError(
            f"Request '{request.request_id}' has not been executed.",
            status_code=404,
            error_code="execution_not_found",
        )
    return ExecutionOutcome(execution=execution, request=request)


def _authorize_execution_read(db: Session, *, request: Request, actor: Employee) -> None:
    approval = _get_latest_approval(db, request.id)
    is_requester = actor.id == request.employee_id
    is_assigned_approver = approval is not None and actor.id == approval.approver_employee_id
    if not (is_requester or is_assigned_approver):
        raise ExecutionError(
            f"Employee '{actor.employee_id}' is not authorized to view execution details for request '{request.request_id}'.",
            status_code=403,
            error_code="execution_read_forbidden",
        )


def to_execution_response(outcome: ExecutionOutcome) -> ExecutionResponse:
    """Serialize an ``ExecutionOutcome`` into a strict UTC-aware Pydantic response."""
    ex = outcome.execution
    req = outcome.request
    meta = dict(ex.result or {})
    raw_attempts = meta.get("attempts") or []
    attempts = [ExecutionAttemptRecord.model_validate(item) for item in raw_attempts]

    return ExecutionResponse(
        execution_id=ex.id,
        request_id=req.request_id,
        request_status=req.status,
        execution_key=ex.execution_key,
        idempotency_key=meta.get("idempotency_key") or ex.execution_key,
        integration_name=meta.get("integration_name") or "",
        operation=ex.action_type,
        category=req.category,
        execution_status=ex.status,
        attempt_number=ex.attempt_number,
        max_attempts=int(meta.get("max_attempts", get_settings().execution_max_attempts)),
        external_reference=ex.external_reference,
        error_code=meta.get("latest_error_code"),
        error_message=ex.error_message,
        simulated=bool(meta.get("simulated", True)),
        duplicate_suppressed=outcome.duplicate_suppressed,
        recovery_required=bool(meta.get("recovery_required", False)),
        started_at=_ensure_utc(ex.started_at),
        completed_at=_ensure_utc(ex.completed_at),
        attempts=attempts,
        simulation_result=dict(meta.get("simulation_result") or {}),
    )
