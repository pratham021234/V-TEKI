"""Read-only audit event search and request/execution timeline service (Stage 8).

Never mutates audit records, strips sensitive comment/content fields, and
handles historical events with optional missing JSON fields safely.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.models.approval import Approval
from app.models.audit import AuditLog
from app.models.employee import Employee
from app.models.execution import ToolExecution
from app.models.request import Request
from app.schemas.analytics import (
    AuditEventListResponse,
    AuditEventSummary,
    ExecutionTimelineResponse,
    RequestTimelineResponse,
    TimeWindowInfo,
    TimelineEntry,
)
from app.services.analytics_service import (
    AnalyticsError,
    ensure_privileged_analytics_role,
)

_SENSITIVE_DETAIL_KEYS = frozenset(
    {"decision_comment", "original_text", "content_hash", "password", "token", "secret", "api_key"}
)

_FAILURE_ACTIONS = frozenset(
    {
        "REQUEST_CLASSIFICATION_FAILED",
        "MONETARY_NORMALIZATION_FAILED",
        "POLICY_EVALUATION_BLOCKED",
        "APPROVER_ROUTING_FAILED",
        "HUMAN_APPROVAL_DENIED",
        "HUMAN_REJECTION_DENIED",
        "INTEGRATION_SIMULATION_FAILED",
        "EXECUTION_AUTHORIZATION_DENIED",
        "EXECUTION_FAILED",
        "EXECUTION_RETRY_FAILED",
        "EXECUTION_RECOVERY_REQUIRED",
        "REQUEST_REJECTED",
    }
)

_SUCCESS_ACTIONS = frozenset(
    {
        "MONETARY_NORMALIZATION_COMPLETED",
        "POLICY_EVALUATION_COMPLETED",
        "APPROVER_ASSIGNED",
        "REQUEST_APPROVED",
        "INTEGRATION_SIMULATION_SUCCEEDED",
        "EXECUTION_SUCCEEDED",
        "EXECUTION_RETRY_SUCCEEDED",
    }
)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_iso_utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return _ensure_utc(value)
    if isinstance(value, str) and value.strip():
        try:
            return _ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
        except ValueError:
            return None
    return None


def _classify_outcome(action: str) -> Literal["success", "failure", "info"]:
    if action in _FAILURE_ACTIONS:
        return "failure"
    if action in _SUCCESS_ACTIONS:
        return "success"
    return "info"


def _sanitize_details(details: Any) -> dict[str, Any]:
    if not isinstance(details, dict):
        return {}
    safe: dict[str, Any] = {}
    for key, val in details.items():
        if str(key).lower() in _SENSITIVE_DETAIL_KEYS:
            continue
        if key == "previous_extraction":
            # Omit full prior extraction dump from search summaries.
            continue
        if isinstance(val, (str, int, float, bool)) or val is None:
            safe[key] = val
        elif isinstance(val, list) and all(isinstance(x, str) for x in val):
            safe[key] = val[:10]
    return safe


def _summarize_audit_event(entry: AuditLog) -> str:
    details = entry.details if isinstance(entry.details, dict) else {}
    parts = [entry.action.replace("_", " ").title()]
    if entry.previous_status != entry.new_status and entry.new_status:
        parts.append(f"({entry.previous_status or 'NONE'} -> {entry.new_status})")
    if details.get("error_code"):
        parts.append(f"[error={details['error_code']}]")
    if details.get("external_reference"):
        parts.append(f"[ref={details['external_reference']}]")
    if details.get("assigned_approver_id"):
        parts.append(f"[approver={details['assigned_approver_id']}]")
    if details.get("attempt_number") is not None:
        parts.append(f"[attempt={details['attempt_number']}]")
    return " ".join(parts)


def search_audit_events(
    db: Session,
    *,
    current_employee: Employee,
    window: TimeWindowInfo,
    request_id: str | None = None,
    action: str | None = None,
    actor_id: str | None = None,
    category: str | None = None,
    outcome: Literal["success", "failure", "info"] | None = None,
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = 1,
    page_size: int = 20,
) -> AuditEventListResponse:
    """Paginated read-only audit event search restricted to privileged roles."""
    ensure_privileged_analytics_role(current_employee)

    filters = []
    if window.from_utc is not None:
        filters.append(AuditLog.timestamp >= window.from_utc)
    if window.to_utc is not None:
        filters.append(AuditLog.timestamp <= window.to_utc)
    if request_id and request_id.strip():
        cleaned_rid = request_id.strip()
        filters.append(
            or_(Request.request_id == cleaned_rid, AuditLog.request_id == cleaned_rid)
        )
    if action and action.strip():
        filters.append(AuditLog.action == action.strip().upper())
    if actor_id and actor_id.strip():
        filters.append(AuditLog.actor_id == actor_id.strip())
    if category and category.strip():
        filters.append(Request.category == category.strip().lower())
    if outcome == "failure":
        filters.append(AuditLog.action.in_(list(_FAILURE_ACTIONS)))
    elif outcome == "success":
        filters.append(AuditLog.action.in_(list(_SUCCESS_ACTIONS)))
    elif outcome == "info":
        excluded = list(_FAILURE_ACTIONS | _SUCCESS_ACTIONS)
        filters.append(~AuditLog.action.in_(excluded))

    count_stmt = (
        select(func.count(AuditLog.id))
        .outerjoin(Request, AuditLog.request_id == Request.id)
    )
    if filters:
        count_stmt = count_stmt.where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    dialect = db.bind.dialect.name if db.bind is not None else ""
    if sort_order == "asc":
        order_clauses = (
            AuditLog.timestamp.asc(),
            text("audit_logs.rowid ASC") if dialect == "sqlite" else AuditLog.id.asc(),
        )
    else:
        order_clauses = (
            AuditLog.timestamp.desc(),
            text("audit_logs.rowid DESC") if dialect == "sqlite" else AuditLog.id.desc(),
        )

    stmt = (
        select(AuditLog, Request.request_id, Request.category)
        .outerjoin(Request, AuditLog.request_id == Request.id)
        .order_by(*order_clauses)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if filters:
        stmt = stmt.where(*filters)

    rows = db.execute(stmt).all()
    items = [
        AuditEventSummary(
            event_id=entry.event_id,
            request_id=human_rid,
            actor_id=entry.actor_id,
            action=entry.action,
            category=cat,
            outcome=_classify_outcome(entry.action),
            previous_status=entry.previous_status,
            new_status=entry.new_status,
            timestamp=_ensure_utc(entry.timestamp),
            safe_details=_sanitize_details(entry.details),
        )
        for entry, human_rid, cat in rows
    ]

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return AuditEventListResponse(
        time_window=window,
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_request_timeline(
    db: Session,
    *,
    request_identifier: str,
    current_employee: Employee,
) -> RequestTimelineResponse:
    """Return chronological lifecycle timeline for a request (requester or assigned approver)."""
    cleaned = request_identifier.strip()
    request = db.scalar(
        select(Request).where(or_(Request.request_id == cleaned, Request.id == cleaned))
    )
    if request is None:
        raise AnalyticsError(
            f"Request '{request_identifier}' was not found.",
            status_code=404,
            error_code="request_not_found",
        )

    approval = db.scalar(
        select(Approval)
        .where(Approval.request_id == request.id)
        .order_by(Approval.created_at.desc(), Approval.id.desc())
        .limit(1)
    )
    is_requester = current_employee.id == request.employee_id
    is_assigned_approver = approval is not None and current_employee.id == approval.approver_employee_id
    if not (is_requester or is_assigned_approver):
        raise AnalyticsError(
            f"Employee '{current_employee.employee_id}' is not authorized to view timeline for '{request.request_id}'.",
            status_code=403,
            error_code="timeline_access_denied",
        )

    dialect = db.bind.dialect.name if db.bind is not None else ""
    tie_breaker = text("rowid ASC") if dialect == "sqlite" else AuditLog.id.asc()
    audits = db.scalars(
        select(AuditLog)
        .where(AuditLog.request_id == request.id)
        .order_by(AuditLog.timestamp.asc(), tie_breaker)
    ).all()

    entries = [
        TimelineEntry(
            entry_type="audit_event",
            event_id=a.event_id,
            action=a.action,
            actor_id=a.actor_id,
            previous_status=a.previous_status,
            new_status=a.new_status,
            outcome=_classify_outcome(a.action),
            summary=_summarize_audit_event(a),
            timestamp=_ensure_utc(a.timestamp),
            metadata=_sanitize_details(a.details),
        )
        for a in audits
    ]

    return RequestTimelineResponse(
        request_id=request.request_id,
        current_status=request.status,
        category=request.category,
        entries=entries,
        missing_event_note="Only persisted audit events are returned; missing stages are never fabricated.",
    )


def get_execution_timeline(
    db: Session,
    *,
    execution_id: str,
    current_employee: Employee,
) -> ExecutionTimelineResponse:
    """Return chronological attempt + audit timeline for one execution."""
    execution = db.get(ToolExecution, execution_id)
    if execution is None:
        raise AnalyticsError(
            f"Execution '{execution_id}' was not found.",
            status_code=404,
            error_code="execution_not_found",
        )

    request = db.get(Request, execution.request_id)
    if request is None:
        raise AnalyticsError("Associated request not found.", status_code=404, error_code="request_not_found")

    approval = db.scalar(
        select(Approval)
        .where(Approval.request_id == request.id)
        .order_by(Approval.created_at.desc(), Approval.id.desc())
        .limit(1)
    )
    is_requester = current_employee.id == request.employee_id
    is_assigned_approver = approval is not None and current_employee.id == approval.approver_employee_id
    is_privileged = current_employee.role in {"manager", "finance_approver", "it_admin"}
    if not (is_requester or is_assigned_approver or is_privileged):
        raise AnalyticsError(
            f"Employee '{current_employee.employee_id}' is not authorized to view execution timeline '{execution_id}'.",
            status_code=403,
            error_code="timeline_access_denied",
        )

    entries: list[TimelineEntry] = []

    # 1. Execution audit events on this request.
    dialect = db.bind.dialect.name if db.bind is not None else ""
    tie_breaker = text("rowid ASC") if dialect == "sqlite" else AuditLog.id.asc()
    audits = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.request_id == request.id,
            AuditLog.action.like("EXECUTION_%"),
        )
        .order_by(AuditLog.timestamp.asc(), tie_breaker)
    ).all()
    for a in audits:
        details = a.details if isinstance(a.details, dict) else {}
        if details.get("execution_id") and details["execution_id"] != execution.id:
            continue
        entries.append(
            TimelineEntry(
                entry_type="audit_event",
                event_id=a.event_id,
                action=a.action,
                actor_id=a.actor_id,
                previous_status=a.previous_status,
                new_status=a.new_status,
                outcome=_classify_outcome(a.action),
                summary=_summarize_audit_event(a),
                timestamp=_ensure_utc(a.timestamp),
                metadata=_sanitize_details(details),
            )
        )

    # 2. Structured persisted attempts (without exposing raw simulation payloads).
    meta = execution.result if isinstance(execution.result, dict) else {}
    for att in meta.get("attempts") or []:
        if not isinstance(att, dict):
            continue
        status_val = str(att.get("status") or "UNKNOWN")
        ts = _parse_iso_utc(att.get("completed_at") or att.get("started_at")) or _ensure_utc(execution.created_at)
        entries.append(
            TimelineEntry(
                entry_type="execution_attempt",
                event_id=None,
                action=f"ATTEMPT_{att.get('attempt_number')}_{status_val}",
                actor_id=None,
                previous_status=None,
                new_status=status_val,
                outcome="success" if status_val == "SUCCEEDED" else ("failure" if status_val == "FAILED" else "info"),
                summary=(
                    f"Simulated attempt #{att.get('attempt_number')} on "
                    f"{att.get('integration_name')} -> {status_val}"
                    + (f" [error={att.get('error_code')}]" if att.get("error_code") else "")
                    + (f" [ref={att.get('external_reference')}]" if att.get("external_reference") else "")
                ),
                timestamp=ts,
                metadata={
                    "attempt_number": att.get("attempt_number"),
                    "integration_name": att.get("integration_name"),
                    "operation": att.get("operation"),
                    "duration_ms": att.get("duration_ms"),
                    "error_code": att.get("error_code"),
                    "external_reference": att.get("external_reference"),
                    "simulated": True,
                },
            )
        )

    entries.sort(key=lambda e: (e.timestamp, 0 if e.entry_type == "audit_event" else 1, e.action))

    return ExecutionTimelineResponse(
        execution_id=execution.id,
        request_id=request.request_id,
        execution_key=execution.execution_key,
        execution_status=execution.status,
        attempt_number=execution.attempt_number,
        simulated=True,
        entries=entries,
    )
