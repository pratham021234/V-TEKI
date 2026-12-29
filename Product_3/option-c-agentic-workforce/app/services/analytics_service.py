"""Database-backed operational analytics service for WorkFlowGuard (Stage 8).

Design guarantees:
- All counts derive strictly from persisted SQLite records (zero hardcoded values).
- Uses SQL ``GROUP BY`` aggregation wherever practical; JSON attempt inspection
  is isolated to ``_collect_attempt_records`` over ``tool_executions`` only
  (never scans ``audit_logs`` for overview counts).
- Retries are never counted as separate requests.
- Division-by-zero safely returns ``None`` with explicit denominator documentation.
- All integration metrics are explicitly labeled as simulated.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.states import (
    ApprovalDecision,
    ExecutionStatus,
    WORKFLOW_STATES,
    WorkflowState,
)
from app.models.approval import Approval
from app.models.audit import AuditLog
from app.models.employee import Employee
from app.models.execution import ToolExecution
from app.models.extraction import RequestExtraction
from app.models.idempotency import IdempotencyRecord
from app.models.request import Request
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    ApprovalAnalyticsResponse,
    CategoryAnalyticsResponse,
    CategoryMetricItem,
    FailureAnalyticsResponse,
    IntegrationAnalyticsResponse,
    IntegrationMetricItem,
    TimePeriod,
    TimeWindowInfo,
    WorkflowFunnelResponse,
)
from app.services.audit_service import AuditAction

PRIVILEGED_ANALYTICS_ROLES = frozenset({"manager", "finance_approver", "it_admin"})

_SIMULATED_NOTE = (
    "All integration and execution metrics reflect local deterministic mock "
    "adapters only, NOT real ERP, IAM, HR, or procurement platforms."
)


class AnalyticsError(Exception):
    """Domain exception carrying an explicit HTTP status code for analytics errors."""

    def __init__(self, message: str, *, status_code: int, error_code: str) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


def ensure_privileged_analytics_role(employee: Employee) -> None:
    """Restrict aggregate analytics and global audit search to privileged roles."""
    if not employee.is_active or employee.role not in PRIVILEGED_ANALYTICS_ROLES:
        raise AnalyticsError(
            f"Employee '{employee.employee_id}' with role '{employee.role}' "
            "is not authorized to access operational analytics.",
            status_code=403,
            error_code="analytics_access_denied",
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
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return _ensure_utc(parsed)
        except ValueError:
            return None
    return None


def resolve_time_window(
    *,
    from_dt: datetime | None = None,
    to_dt: datetime | None = None,
    period: TimePeriod | str | None = None,
    now_utc: datetime | None = None,
) -> TimeWindowInfo:
    """Validate and resolve a UTC inclusive time window."""
    reference_now = _ensure_utc(now_utc) or datetime.now(timezone.utc)

    if from_dt is not None and from_dt.tzinfo is None:
        raise AnalyticsError(
            "'from' timestamp must include timezone information (e.g., 'Z' or '+00:00').",
            status_code=422,
            error_code="naive_timestamp",
        )
    if to_dt is not None and to_dt.tzinfo is None:
        raise AnalyticsError(
            "'to' timestamp must include timezone information (e.g., 'Z' or '+00:00').",
            status_code=422,
            error_code="naive_timestamp",
        )

    eff_from = _ensure_utc(from_dt)
    eff_to = _ensure_utc(to_dt)
    period_label = TimePeriod.ALL.value

    if period is not None:
        raw_period = period.value if isinstance(period, TimePeriod) else str(period).strip().lower()
        try:
            parsed_period = TimePeriod(raw_period)
        except ValueError as exc:
            raise AnalyticsError(
                f"Unsupported period '{period}'. Allowed: 24h, 7d, 30d, 90d, all.",
                status_code=422,
                error_code="invalid_period",
            ) from exc
        period_label = parsed_period.value
        if eff_from is None and parsed_period != TimePeriod.ALL:
            hours_map = {
                TimePeriod.LAST_24H: 24,
                TimePeriod.LAST_7D: 24 * 7,
                TimePeriod.LAST_30D: 24 * 30,
                TimePeriod.LAST_90D: 24 * 90,
            }
            eff_from = reference_now - timedelta(hours=hours_map[parsed_period])
            if eff_to is None:
                eff_to = reference_now
    elif eff_from is not None or eff_to is not None:
        period_label = "custom"

    if eff_from is not None and eff_to is not None and eff_from > eff_to:
        raise AnalyticsError(
            "'from' timestamp cannot be after 'to' timestamp.",
            status_code=422,
            error_code="invalid_time_range",
        )

    return TimeWindowInfo(
        period=period_label,
        from_utc=eff_from,
        to_utc=eff_to,
        inclusive=True,
        timezone="UTC",
    )


def _apply_window(column, window: TimeWindowInfo) -> list:
    clauses = []
    if window.from_utc is not None:
        clauses.append(column >= window.from_utc)
    if window.to_utc is not None:
        clauses.append(column <= window.to_utc)
    return clauses


def _safe_rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 4)


def _collect_attempt_records(
    db: Session,
    window: TimeWindowInfo,
) -> tuple[list[tuple[ToolExecution, str | None, dict[str, Any]]], list[tuple[ToolExecution, str | None]]]:
    """Load persisted ``tool_executions`` (joined with category) for JSON attempt metrics.

    Isolated here so overview/funnel SQL queries stay lightweight and only
    execution-level attempt details are parsed in Python.
    """
    stmt = (
        select(ToolExecution, Request.category)
        .join(Request, ToolExecution.request_id == Request.id)
    )
    clauses = _apply_window(ToolExecution.created_at, window)
    if clauses:
        stmt = stmt.where(*clauses)

    exec_rows = list(db.execute(stmt).all())
    attempts: list[tuple[ToolExecution, str | None, dict[str, Any]]] = []
    for ex, cat in exec_rows:
        meta = ex.result if isinstance(ex.result, dict) else {}
        for item in meta.get("attempts") or []:
            if isinstance(item, dict):
                attempts.append((ex, cat, item))
    return attempts, exec_rows


def get_overview_analytics(
    db: Session,
    *,
    window: TimeWindowInfo,
) -> AnalyticsOverviewResponse:
    """Compute the executive operational overview strictly from persisted records."""
    req_clauses = _apply_window(Request.created_at, window)

    total_requests = int(db.scalar(select(func.count(Request.id))) or 0)
    req_in_window_stmt = select(func.count(Request.id))
    if req_clauses:
        req_in_window_stmt = req_in_window_stmt.where(*req_clauses)
    requests_in_window = int(db.scalar(req_in_window_stmt) or 0)

    # DB-side GROUP BY status.
    status_stmt = select(Request.status, func.count(Request.id))
    if req_clauses:
        status_stmt = status_stmt.where(*req_clauses)
    status_rows = db.execute(status_stmt.group_by(Request.status)).all()
    requests_by_status = {str(st): int(cnt) for st, cnt in status_rows}

    # DB-side GROUP BY category.
    cat_stmt = select(func.coalesce(Request.category, "unclassified"), func.count(Request.id))
    if req_clauses:
        cat_stmt = cat_stmt.where(*req_clauses)
    cat_rows = db.execute(cat_stmt.group_by(func.coalesce(Request.category, "unclassified"))).all()
    requests_by_category = {str(cat): int(cnt) for cat, cnt in cat_rows}

    # DB-side approval counts.
    app_clauses = _apply_window(Approval.created_at, window)
    app_stmt = select(Approval.decision, func.count(Approval.id))
    if app_clauses:
        app_stmt = app_stmt.where(*app_clauses)
    app_counts = {str(d): int(c) for d, c in db.execute(app_stmt.group_by(Approval.decision)).all()}
    pending_approval_count = app_counts.get(ApprovalDecision.PENDING.value, 0)
    approved_count = app_counts.get(ApprovalDecision.APPROVED.value, 0)
    rejected_count = app_counts.get(ApprovalDecision.REJECTED.value, 0)

    # DB-side execution status counts.
    exec_clauses = _apply_window(ToolExecution.created_at, window)
    ex_stmt = select(ToolExecution.status, func.count(ToolExecution.id))
    if exec_clauses:
        ex_stmt = ex_stmt.where(*exec_clauses)
    ex_counts = {str(s): int(c) for s, c in db.execute(ex_stmt.group_by(ToolExecution.status)).all()}
    completed_exec = ex_counts.get(ExecutionStatus.SUCCEEDED.value, 0)
    failed_exec = ex_counts.get(ExecutionStatus.FAILED.value, 0)
    executing_exec = ex_counts.get(ExecutionStatus.RUNNING.value, 0)

    # Attempt counts & average duration isolated to tool_executions.
    attempts, exec_rows = _collect_attempt_records(db, window)
    total_attempts = len(attempts) if attempts else sum(ex.attempt_number for ex, _ in exec_rows)
    retry_count = sum(max(0, ex.attempt_number - 1) for ex, _ in exec_rows)
    durations = [
        float(att["duration_ms"])
        for _, _, att in attempts
        if isinstance(att.get("duration_ms"), (int, float)) and float(att["duration_ms"]) >= 0
    ]
    avg_duration = round(sum(durations) / len(durations), 2) if durations else None

    # Distinct requests blocked by policy (DB-side COUNT DISTINCT on audit_logs).
    blk_clauses = [AuditLog.action == AuditAction.POLICY_EVALUATION_BLOCKED.value]
    blk_clauses.extend(_apply_window(AuditLog.timestamp, window))
    policy_blocked_count = int(
        db.scalar(select(func.count(func.distinct(AuditLog.request_id))).where(*blk_clauses)) or 0
    )

    idem_clauses = _apply_window(IdempotencyRecord.created_at, window)
    idem_stmt = select(func.count(IdempotencyRecord.id))
    if idem_clauses:
        idem_stmt = idem_stmt.where(*idem_clauses)
    idempotency_record_count = int(db.scalar(idem_stmt) or 0)

    exec_terminal_total = completed_exec + failed_exec
    decision_total = approved_count + rejected_count

    return AnalyticsOverviewResponse(
        time_window=window,
        total_requests=total_requests,
        requests_in_window=requests_in_window,
        requests_by_status=requests_by_status,
        requests_by_category=requests_by_category,
        pending_approval_count=pending_approval_count,
        approved_count=approved_count,
        rejected_count=rejected_count,
        completed_execution_count=completed_exec,
        failed_execution_count=failed_exec,
        currently_executing_count=executing_exec,
        total_execution_attempts=total_attempts,
        retry_count=retry_count,
        execution_success_rate=_safe_rate(completed_exec, exec_terminal_total),
        execution_failure_rate=_safe_rate(failed_exec, exec_terminal_total),
        average_execution_duration_ms=avg_duration,
        approval_rate=_safe_rate(approved_count, decision_total),
        needs_info_count=requests_by_status.get(WorkflowState.NEEDS_INFO.value, 0),
        policy_blocked_count=policy_blocked_count,
        idempotency_record_count=idempotency_record_count,
        denominators={
            "execution_success_rate": "completed_execution_count / (completed_execution_count + failed_execution_count)",
            "execution_failure_rate": "failed_execution_count / (completed_execution_count + failed_execution_count)",
            "approval_rate": "approved_count / (approved_count + rejected_count)",
            "retry_count": "sum(max(0, attempt_number - 1)) across logical tool_executions (retries are never counted as requests)",
        },
        simulated_metrics_note=_SIMULATED_NOTE,
    )


def get_workflow_funnel(
    db: Session,
    *,
    window: TimeWindowInfo,
) -> WorkflowFunnelResponse:
    """Return current-state counts separately from historical distinct-request event counts."""
    req_clauses = _apply_window(Request.created_at, window)
    st_stmt = select(Request.status, func.count(Request.id))
    if req_clauses:
        st_stmt = st_stmt.where(*req_clauses)
    raw_status = {str(s): int(c) for s, c in db.execute(st_stmt.group_by(Request.status)).all()}
    current_state_counts = {state: raw_status.get(state, 0) for state in WORKFLOW_STATES}

    tracked_events = {
        "SUBMITTED": AuditAction.REQUEST_SUBMITTED.value,
        "VALIDATING": AuditAction.REQUEST_CLASSIFICATION_STARTED.value,
        "NEEDS_INFO": AuditAction.REQUEST_NEEDS_INFORMATION.value,
        "PENDING_APPROVAL": AuditAction.APPROVER_ASSIGNED.value,
        "APPROVED": AuditAction.REQUEST_APPROVED.value,
        "REJECTED": AuditAction.REQUEST_REJECTED.value,
        "EXECUTING": AuditAction.EXECUTION_STARTED.value,
        "COMPLETED": AuditAction.EXECUTION_SUCCEEDED.value,
        "FAILED": AuditAction.EXECUTION_FAILED.value,
    }
    aud_clauses = _apply_window(AuditLog.timestamp, window)
    hist_stmt = select(AuditLog.action, func.count(func.distinct(AuditLog.request_id))).where(
        AuditLog.action.in_(list(tracked_events.values())),
        *aud_clauses,
    )
    raw_hist = {str(a): int(c) for a, c in db.execute(hist_stmt.group_by(AuditLog.action)).all()}

    # Include requests recovered on retry in historical COMPLETED count.
    retry_succ_clauses = [
        AuditLog.action == AuditAction.EXECUTION_RETRY_SUCCEEDED.value,
        *aud_clauses,
    ]
    retry_succ_ids = set(
        db.scalars(select(AuditLog.request_id).where(*retry_succ_clauses)).all()
    )
    exec_succ_ids = set(
        db.scalars(
            select(AuditLog.request_id).where(
                AuditLog.action == AuditAction.EXECUTION_SUCCEEDED.value,
                *aud_clauses,
            )
        ).all()
    )
    all_completed_distinct = len({rid for rid in (retry_succ_ids | exec_succ_ids) if rid is not None})

    historical_event_counts = {
        stage: (all_completed_distinct if stage == "COMPLETED" else raw_hist.get(action, 0))
        for stage, action in tracked_events.items()
    }

    return WorkflowFunnelResponse(
        time_window=window,
        current_state_counts=current_state_counts,
        historical_event_counts=historical_event_counts,
        limitations=[
            "current_state_counts partition requests by their latest persisted status only.",
            "historical_event_counts count distinct request_ids with at least one matching audit event; stages are non-additive because requests traverse multiple stages.",
            "Retry attempts are NOT double-counted as separate requests.",
            "If a request predates an audited event type, historical_event_counts reflects only actually recorded events.",
        ],
    )


def get_category_analytics(
    db: Session,
    *,
    window: TimeWindowInfo,
) -> CategoryAnalyticsResponse:
    """Compute per-category request, approval, and simulated execution metrics."""
    req_clauses = _apply_window(Request.created_at, window)
    stmt = select(func.coalesce(Request.category, "unclassified"), Request.status, func.count(Request.id))
    if req_clauses:
        stmt = stmt.where(*req_clauses)
    rows = db.execute(
        stmt.group_by(func.coalesce(Request.category, "unclassified"), Request.status)
    ).all()

    dist_by_cat: dict[str, dict[str, int]] = defaultdict(dict)
    totals_by_cat: dict[str, int] = defaultdict(int)
    for cat, st, cnt in rows:
        dist_by_cat[str(cat)][str(st)] = int(cnt)
        totals_by_cat[str(cat)] += int(cnt)

    # Approval decisions grouped by category.
    app_clauses = _apply_window(Approval.created_at, window)
    app_stmt = (
        select(func.coalesce(Request.category, "unclassified"), Approval.decision, func.count(Approval.id))
        .join(Request, Approval.request_id == Request.id)
    )
    if app_clauses:
        app_stmt = app_stmt.where(*app_clauses)
    app_by_cat: dict[str, dict[str, int]] = defaultdict(dict)
    for cat, dec, cnt in db.execute(
        app_stmt.group_by(func.coalesce(Request.category, "unclassified"), Approval.decision)
    ).all():
        app_by_cat[str(cat)][str(dec)] = int(cnt)

    # Executions & retry attempts grouped by category.
    _, exec_rows = _collect_attempt_records(db, window)
    exec_completed: Counter[str] = Counter()
    exec_failed: Counter[str] = Counter()
    retry_attempts: Counter[str] = Counter()
    for ex, cat in exec_rows:
        key = cat or "unclassified"
        if ex.status == ExecutionStatus.SUCCEEDED.value:
            exec_completed[key] += 1
        elif ex.status == ExecutionStatus.FAILED.value:
            exec_failed[key] += 1
        retry_attempts[key] += max(0, ex.attempt_number - 1)

    ordered_cats = ["invoice", "system_access", "leave", "equipment"]
    extra_cats = sorted(k for k in totals_by_cat if k not in ordered_cats)
    all_cats = ordered_cats + extra_cats

    items: list[CategoryMetricItem] = []
    for cat in all_cats:
        comp = exec_completed[cat]
        fail = exec_failed[cat]
        denom = comp + fail
        items.append(
            CategoryMetricItem(
                category=cat,
                total_requests=totals_by_cat.get(cat, 0),
                status_distribution=dict(sorted(dist_by_cat.get(cat, {}).items())),
                approved_requests=app_by_cat.get(cat, {}).get(ApprovalDecision.APPROVED.value, 0),
                rejected_requests=app_by_cat.get(cat, {}).get(ApprovalDecision.REJECTED.value, 0),
                completed_executions=comp,
                failed_executions=fail,
                retry_attempts=retry_attempts[cat],
                execution_success_rate=_safe_rate(comp, denom),
                success_rate_denominator=denom,
                simulated=True,
            )
        )

    return CategoryAnalyticsResponse(
        time_window=window,
        categories=items,
        simulated_metrics_note=_SIMULATED_NOTE,
    )


def get_integration_analytics(
    db: Session,
    *,
    window: TimeWindowInfo,
) -> IntegrationAnalyticsResponse:
    """Compute simulated per-adapter attempt performance from persisted execution history."""
    attempts, _ = _collect_attempt_records(db, window)

    grouped: dict[str, dict[str, Any]] = {}
    for _ex, cat, att in attempts:
        name = str(att.get("integration_name") or "unknown")
        bucket = grouped.setdefault(
            name,
            {
                "category": cat,
                "total": 0,
                "succeeded": 0,
                "failed": 0,
                "durations": [],
                "latest_ts": None,
                "failure_codes": Counter(),
            },
        )
        bucket["total"] += 1
        if att.get("status") == ExecutionStatus.SUCCEEDED.value:
            bucket["succeeded"] += 1
        elif att.get("status") == ExecutionStatus.FAILED.value:
            bucket["failed"] += 1
            if att.get("error_code"):
                bucket["failure_codes"][str(att["error_code"])] += 1

        dur = att.get("duration_ms")
        if isinstance(dur, (int, float)) and float(dur) >= 0:
            bucket["durations"].append(float(dur))

        ts = _parse_iso_utc(att.get("completed_at") or att.get("started_at"))
        if ts is not None and (bucket["latest_ts"] is None or ts > bucket["latest_ts"]):
            bucket["latest_ts"] = ts

    items = [
        IntegrationMetricItem(
            integration_name=name,
            category=data["category"],
            total_attempts=data["total"],
            successful_attempts=data["succeeded"],
            failed_attempts=data["failed"],
            failure_rate=_safe_rate(data["failed"], data["total"]),
            average_duration_ms=(
                round(sum(data["durations"]) / len(data["durations"]), 2)
                if data["durations"]
                else None
            ),
            most_recent_attempt_at=data["latest_ts"],
            top_failure_codes=dict(data["failure_codes"].most_common()),
            simulated=True,
        )
        for name, data in sorted(grouped.items())
    ]

    return IntegrationAnalyticsResponse(
        time_window=window,
        integrations=items,
        disclaimer=_SIMULATED_NOTE,
    )


def get_failure_analytics(
    db: Session,
    *,
    window: TimeWindowInfo,
) -> FailureAnalyticsResponse:
    """Distinguish failed attempts, logical failures, recovered executions, and unresolved failures."""
    attempts, exec_rows = _collect_attempt_records(db, window)
    default_max_attempts = get_settings().execution_max_attempts

    failed_attempts = 0
    failure_codes: Counter[str] = Counter()
    failures_by_category: Counter[str] = Counter()
    failures_by_integration: Counter[str] = Counter()
    execs_with_any_failure: set[str] = set()

    for ex, cat, att in attempts:
        if att.get("status") == ExecutionStatus.FAILED.value:
            failed_attempts += 1
            execs_with_any_failure.add(ex.id)
            if att.get("error_code"):
                failure_codes[str(att["error_code"])] += 1
            failures_by_category[cat or "unclassified"] += 1
            failures_by_integration[str(att.get("integration_name") or "unknown")] += 1

    recovered = 0
    unresolved = 0
    retry_count = 0
    recovery_required_count = 0
    exhausted_retry_count = 0

    for ex, _cat in exec_rows:
        meta = ex.result if isinstance(ex.result, dict) else {}
        retry_count += max(0, ex.attempt_number - 1)
        if meta.get("recovery_required"):
            recovery_required_count += 1
        max_att = int(meta.get("max_attempts") or default_max_attempts)
        if ex.status == ExecutionStatus.FAILED.value:
            unresolved += 1
            execs_with_any_failure.add(ex.id)
            if ex.attempt_number >= max_att:
                exhausted_retry_count += 1
        elif ex.status == ExecutionStatus.SUCCEEDED.value and ex.id in execs_with_any_failure:
            recovered += 1

    failed_logical = len(execs_with_any_failure)

    return FailureAnalyticsResponse(
        time_window=window,
        failed_logical_executions=failed_logical,
        failed_attempts=failed_attempts,
        recovered_executions=recovered,
        unresolved_failed_executions=unresolved,
        retry_count=retry_count,
        retry_recovery_rate=_safe_rate(recovered, failed_logical),
        recovery_required_count=recovery_required_count,
        exhausted_retry_count=exhausted_retry_count,
        failure_codes=dict(failure_codes.most_common()),
        failures_by_category=dict(failures_by_category.most_common()),
        failures_by_integration=dict(failures_by_integration.most_common()),
        denominators={
            "retry_recovery_rate": "recovered_executions / failed_logical_executions (executions that had at least one failed attempt)",
            "failed_logical_executions": "count of distinct tool_executions that experienced >= 1 failed attempt or ended FAILED",
        },
        simulated=True,
    )


def get_approval_analytics(
    db: Session,
    *,
    window: TimeWindowInfo,
    now_utc: datetime | None = None,
) -> ApprovalAnalyticsResponse:
    """Compute privacy-safe approval metrics with NO comments or employee PII."""
    reference_now = _ensure_utc(now_utc) or datetime.now(timezone.utc)
    app_clauses = _apply_window(Approval.created_at, window)

    stmt = (
        select(
            Approval,
            Request.category,
            Employee.role,
            RequestExtraction.extracted_data,
        )
        .join(Request, Approval.request_id == Request.id)
        .join(Employee, Approval.approver_employee_id == Employee.id)
        .outerjoin(RequestExtraction, RequestExtraction.request_id == Request.id)
    )
    if app_clauses:
        stmt = stmt.where(*app_clauses)

    rows = db.execute(stmt).all()
    seen_approvals: set[str] = set()

    pending_count = 0
    approved_count = 0
    rejected_count = 0
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"pending": 0, "approved": 0, "rejected": 0})
    by_role: dict[str, dict[str, int]] = defaultdict(lambda: {"pending": 0, "approved": 0, "rejected": 0})
    decision_seconds: list[float] = []
    oldest_pending_ts: datetime | None = None

    for approval, cat, approver_role, ext_data in rows:
        if approval.id in seen_approvals:
            continue
        seen_approvals.add(approval.id)

        cat_key = cat or "unclassified"
        role_key = str(approver_role)
        dec = approval.decision

        if dec == ApprovalDecision.PENDING.value:
            pending_count += 1
            by_category[cat_key]["pending"] += 1
            by_role[role_key]["pending"] += 1
            created_utc = _ensure_utc(approval.created_at)
            if created_utc is not None and (oldest_pending_ts is None or created_utc < oldest_pending_ts):
                oldest_pending_ts = created_utc
        elif dec == ApprovalDecision.APPROVED.value:
            approved_count += 1
            by_category[cat_key]["approved"] += 1
            by_role[role_key]["approved"] += 1
            created_utc = _ensure_utc(approval.created_at)
            decided_utc = _ensure_utc(approval.approved_at)
            if created_utc and decided_utc and decided_utc >= created_utc:
                decision_seconds.append((decided_utc - created_utc).total_seconds())
        elif dec == ApprovalDecision.REJECTED.value:
            rejected_count += 1
            by_category[cat_key]["rejected"] += 1
            by_role[role_key]["rejected"] += 1
            created_utc = _ensure_utc(approval.created_at)
            meta = (ext_data or {}).get("approval_decision") if isinstance(ext_data, dict) else None
            decided_utc = _parse_iso_utc(meta.get("decided_at")) if isinstance(meta, dict) else None
            if created_utc and decided_utc and decided_utc >= created_utc:
                decision_seconds.append((decided_utc - created_utc).total_seconds())

    avg_decision_s = (
        round(sum(decision_seconds) / len(decision_seconds), 3)
        if decision_seconds
        else None
    )
    oldest_age_s = (
        round(max(0.0, (reference_now - oldest_pending_ts).total_seconds()), 2)
        if oldest_pending_ts is not None
        else None
    )

    return ApprovalAnalyticsResponse(
        time_window=window,
        pending_count=pending_count,
        approved_count=approved_count,
        rejected_count=rejected_count,
        by_category={k: dict(v) for k, v in sorted(by_category.items())},
        by_approver_role={k: dict(v) for k, v in sorted(by_role.items())},
        average_decision_time_seconds=avg_decision_s,
        oldest_pending_age_seconds=oldest_age_s,
        throughput_count=approved_count + rejected_count,
        decision_time_sample_count=len(decision_seconds),
        notes=[
            "Private approval comments and employee identifiers/emails are excluded from aggregate analytics.",
            "Decision time uses approved_at for approvals and extracted_data.approval_decision.decided_at for rejections.",
        ],
    )
