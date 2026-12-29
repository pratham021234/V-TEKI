"""Employee request intake service with DB-backed idempotency protection."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    InactiveEmployeeError,
    MissingIdentityError,
    SecurityError,
    UnknownEmployeeError,
    require_active_employee,
)
from app.core.states import WorkflowState
from app.models.employee import Employee
from app.models.idempotency import IdempotencyRecord
from app.models.request import Request
from app.services.audit_service import AuditAction, record_audit_event

MAX_IDEMPOTENCY_KEY_LENGTH = 128
_MAX_SUBMIT_RETRIES = 5


class IntakeError(Exception):
    """Domain exception carrying an explicit HTTP status code for intake failures."""

    def __init__(self, message: str, *, status_code: int, error_code: str) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class IdempotencyConflictError(IntakeError):
    """Raised when an existing idempotency key is reused with different content."""

    def __init__(self, idempotency_key: str) -> None:
        super().__init__(
            f"Idempotency-Key '{idempotency_key}' was already used with different request content.",
            status_code=409,
            error_code="idempotency_conflict",
        )


@dataclass(frozen=True)
class IntakeResult:
    """Result returned by ``submit_request``."""

    request: Request
    employee: Employee
    is_duplicate: bool


def compute_content_hash(employee_id: str, request_text: str) -> str:
    """Compute a deterministic SHA-256 hash over employee ID and exact request text."""
    canonical = json.dumps(
        {"employee_id": employee_id, "request_text": request_text},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _resolve_idempotency_key(raw_key: str | None) -> str:
    if raw_key is None:
        return f"auto-{uuid.uuid4()}"
    cleaned = raw_key.strip()
    if not cleaned:
        raise IntakeError(
            "Idempotency-Key header cannot be empty or whitespace when provided.",
            status_code=422,
            error_code="invalid_idempotency_key",
        )
    if len(cleaned) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise IntakeError(
            f"Idempotency-Key exceeds maximum length of {MAX_IDEMPOTENCY_KEY_LENGTH} characters.",
            status_code=422,
            error_code="invalid_idempotency_key",
        )
    return cleaned


def _resolve_submitting_employee(
    db: Session,
    *,
    body_employee_id: str | None,
    header_employee_id: str | None,
) -> Employee:
    cleaned_body = body_employee_id.strip() if body_employee_id else None
    cleaned_header = header_employee_id.strip() if header_employee_id else None

    if cleaned_body and cleaned_header and cleaned_body != cleaned_header:
        raise IntakeError(
            "Employee identifier in request body does not match X-Employee-Id header.",
            status_code=403,
            error_code="identity_mismatch",
        )

    effective_id = cleaned_body or cleaned_header
    if not effective_id:
        raise IntakeError(
            "employee_id is required in the request body or X-Employee-Id header.",
            status_code=422,
            error_code="missing_employee_id",
        )

    try:
        return require_active_employee(db, effective_id)
    except UnknownEmployeeError as exc:
        raise IntakeError(
            exc.message,
            status_code=404,
            error_code="unknown_employee",
        ) from exc
    except InactiveEmployeeError as exc:
        raise IntakeError(
            exc.message,
            status_code=403,
            error_code="inactive_employee",
        ) from exc
    except (MissingIdentityError, SecurityError) as exc:
        raise IntakeError(
            exc.message,
            status_code=exc.status_code,
            error_code=exc.error_code,
        ) from exc


def _generate_next_request_id(db: Session, year: int) -> str:
    prefix = f"REQ-{year}-"
    latest = db.scalar(
        select(Request.request_id)
        .where(Request.request_id.like(f"{prefix}%"))
        .order_by(Request.request_id.desc())
        .limit(1)
    )
    if latest is None:
        return f"{prefix}00001"
    suffix = latest[len(prefix) :]
    try:
        seq = int(suffix) + 1
    except ValueError:
        seq = 1
    return f"{prefix}{seq:05d}"


def _handle_existing_idempotency_record(
    db: Session,
    existing_record: IdempotencyRecord,
    *,
    content_hash: str,
    actor_employee_id: str,
    idempotency_key: str,
) -> IntakeResult:
    if existing_record.content_hash != content_hash:
        record_audit_event(
            db,
            action=AuditAction.DUPLICATE_SUBMISSION_DETECTED,
            actor_id=actor_employee_id,
            request_db_id=existing_record.request_id,
            details={
                "conflict": True,
                "reason": "idempotency_key_reused_with_different_content",
                "idempotency_key": idempotency_key,
            },
        )
        db.commit()
        raise IdempotencyConflictError(idempotency_key)

    existing_request = db.get(Request, existing_record.request_id)
    if existing_request is None:
        raise IntakeError(
            "Existing idempotency record references a missing request.",
            status_code=500,
            error_code="idempotency_state_error",
        )
    owner = db.get(Employee, existing_request.employee_id)
    if owner is None:
        raise IntakeError(
            "Existing request references a missing employee.",
            status_code=500,
            error_code="employee_state_error",
        )
    return IntakeResult(request=existing_request, employee=owner, is_duplicate=True)


def submit_request(
    db: Session,
    *,
    request_text: str,
    employee_id: str | None = None,
    header_employee_id: str | None = None,
    idempotency_key: str | None = None,
) -> IntakeResult:
    """Validate, persist, and audit a new employee request with idempotency protection."""
    employee = _resolve_submitting_employee(
        db,
        body_employee_id=employee_id,
        header_employee_id=header_employee_id,
    )
    if not request_text or not request_text.strip():
        raise IntakeError(
            "request_text cannot be empty or whitespace.",
            status_code=422,
            error_code="empty_request_text",
        )

    effective_key = _resolve_idempotency_key(idempotency_key)
    content_hash = compute_content_hash(employee.employee_id, request_text)

    # Fast-path lookup for an already recorded idempotency key.
    existing_record = db.scalar(
        select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == effective_key)
    )
    if existing_record is not None:
        return _handle_existing_idempotency_record(
            db,
            existing_record,
            content_hash=content_hash,
            actor_employee_id=employee.employee_id,
            idempotency_key=effective_key,
        )

    current_year = datetime.now(timezone.utc).year
    for attempt in range(_MAX_SUBMIT_RETRIES):
        human_request_id = _generate_next_request_id(db, current_year)
        new_request = Request(
            request_id=human_request_id,
            employee_id=employee.id,
            original_text=request_text,  # Preserved verbatim for auditability.
            category=None,
            status=WorkflowState.SUBMITTED.value,
            idempotency_key=effective_key,
            content_hash=content_hash,
            required_approver_role=None,
        )
        db.add(new_request)

        try:
            db.flush()  # Obtain UUID primary key before inserting child records.

            idempotency_record = IdempotencyRecord(
                idempotency_key=effective_key,
                request_id=new_request.id,
                content_hash=content_hash,
                response_data={
                    "id": new_request.id,
                    "request_id": new_request.request_id,
                    "employee_id": employee.employee_id,
                    "status": new_request.status,
                    "content_hash": content_hash,
                },
            )
            db.add(idempotency_record)

            record_audit_event(
                db,
                action=AuditAction.REQUEST_SUBMITTED,
                actor_id=employee.employee_id,
                request_db_id=new_request.id,
                previous_status=None,
                new_status=WorkflowState.SUBMITTED,
                details={
                    "request_id": new_request.request_id,
                    "idempotency_key": effective_key,
                    "content_hash": content_hash,
                    "text_length": len(request_text),
                },
            )
            db.commit()
            db.refresh(new_request)
            return IntakeResult(request=new_request, employee=employee, is_duplicate=False)
        except IntegrityError:
            db.rollback()
            # Re-check if another concurrent request won the idempotency_key race.
            raced = db.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.idempotency_key == effective_key
                )
            )
            if raced is not None:
                return _handle_existing_idempotency_record(
                    db,
                    raced,
                    content_hash=content_hash,
                    actor_employee_id=employee.employee_id,
                    idempotency_key=effective_key,
                )
            # Otherwise assume sequential request_id collision and retry.
            if attempt == _MAX_SUBMIT_RETRIES - 1:
                raise

    raise IntakeError(
        "Could not generate a unique request identifier after multiple attempts.",
        status_code=500,
        error_code="request_id_generation_failed",
    )
