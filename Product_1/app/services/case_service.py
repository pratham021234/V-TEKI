"""Prompt 07 Enterprise Investigation Workflow & Case Management service layer.

Strict separation:
  - Automated risk/anomaly outputs are preserved as immutable historical snapshots.
  - Analyst observations, findings, and final human decisions are stored separately.
  - Risk scores and anomaly flags NEVER automatically become fraud verdicts or case closures.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.logging import sanitize_dict
from app.models.anomaly import AnomalyResult
from app.models.audit import User
from app.models.case import (
    InvestigationAssignmentHistory,
    InvestigationCase,
    InvestigationDecision,
    InvestigationEvidence,
    InvestigationNote,
    InvestigationNoteRevision,
    InvestigationStatusHistory,
)
from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.risk_snapshot import FeatureSnapshot, RiskReason, RiskSnapshot
from app.models.transaction import Transaction
from app.services.audit_service import record_audit
from app.services.normalization_service import normalize_timestamp_utc
from app.services.reason_registry import derive_assessment_status

# Controlled enumerations
CASE_STATUSES = (
    "OPEN",
    "IN_PROGRESS",
    "PENDING_INFORMATION",
    "ESCALATED",
    "PENDING_REVIEW",
    "RESOLVED",
    "CLOSED",
)
CASE_PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
CASE_TYPES = ("RISK_REVIEW", "ANOMALY_REVIEW", "ACCOUNT_TAKEOVER", "PAYMENT_VELOCITY", "SHARED_DEVICE", "POLICY_REVIEW", "OTHER")
CASE_SOURCE_TYPES = ("MANUAL", "RISK_QUEUE", "CUSTOMER_INVESTIGATION", "ANOMALY_QUEUE", "ESCALATION", "OTHER")
NOTE_TYPES = ("GENERAL", "OBSERVATION", "EVIDENCE_REVIEW", "RISK_ASSESSMENT", "CUSTOMER_CONTACT", "ESCALATION", "DECISION")
EVIDENCE_TYPES = (
    "TRANSACTION_PATTERN",
    "LOGIN_ACTIVITY",
    "DEVICE_ACTIVITY",
    "SHARED_DEVICE",
    "RISK_RULE",
    "ANOMALY_RESULT",
    "FEATURE_SNAPSHOT",
    "ANALYST_OBSERVATION",
    "EXTERNAL_REFERENCE",
    "OTHER",
)
INTERNAL_EVIDENCE_TYPES = {
    "RISK_RULE",
    "ANOMALY_RESULT",
    "FEATURE_SNAPSHOT",
    "LOGIN_ACTIVITY",
    "TRANSACTION_PATTERN",
    "DEVICE_ACTIVITY",
    "SHARED_DEVICE",
}
ALLOWED_DECISIONS = (
    "NO_ISSUE_IDENTIFIED",
    "SUSPICIOUS_ACTIVITY_IDENTIFIED",
    "CONFIRMED_POLICY_VIOLATION",
    "INCONCLUSIVE",
    "REFERRED_FOR_FURTHER_REVIEW",
)
ALLOWED_CLOSURE_OUTCOMES = ALLOWED_DECISIONS + ("ADMINISTRATIVE_CLOSURE",)

# Centralized state machine transition matrix (reopen handled strictly by reopen_case)
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"IN_PROGRESS", "PENDING_INFORMATION", "ESCALATED", "CLOSED"},
    "IN_PROGRESS": {"PENDING_INFORMATION", "ESCALATED", "PENDING_REVIEW", "RESOLVED"},
    "PENDING_INFORMATION": {"IN_PROGRESS", "ESCALATED", "PENDING_REVIEW"},
    "ESCALATED": {"IN_PROGRESS", "PENDING_REVIEW", "RESOLVED"},
    "PENDING_REVIEW": {"IN_PROGRESS", "RESOLVED"},
    "RESOLVED": {"CLOSED"},
    "CLOSED": set(),
}

# Elapsed calendar-hour SLA targets (UTC)
SLA_HOURS_BY_PRIORITY: dict[str, int] = {
    "CRITICAL": 4,
    "HIGH": 24,
    "MEDIUM": 72,
    "LOW": 120,
}

PRIORITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def _utc_now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _fmt_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc(ts: str) -> datetime:
    try:
        norm = normalize_timestamp_utc(ts)
    except ValueError as exc:
        raise ValidationFailedError(f"Invalid timestamp '{ts}': {exc}", error_code="invalid_timestamp") from exc
    return datetime.strptime(norm, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _normalize_ts_or_422(ts: str, field_name: str = "timestamp") -> str:
    try:
        return normalize_timestamp_utc(ts)
    except ValueError as exc:
        raise ValidationFailedError(f"Invalid {field_name} '{ts}': {exc}", error_code="invalid_timestamp") from exc


def _require_text(value: str | None, field_name: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValidationFailedError(f"Field '{field_name}' must contain meaningful non-empty text.", error_code="empty_required_field")
    return cleaned


def _audit_denied(
    db: Session,
    *,
    actor: str,
    actor_role: str,
    entity_type: str,
    entity_id: str | None,
    reason: str,
    request_id: str | None = None,
) -> None:
    record_audit(
        db,
        action="authorization_denied",
        actor=actor,
        actor_role=actor_role,
        entity_type=entity_type,
        entity_id=entity_id,
        status="denied",
        details={"reason": reason},
        request_id=request_id,
        commit=True,
    )


def _ensure_case_access(
    db: Session,
    case: InvestigationCase,
    *,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> None:
    """Enforce horizontal RBAC boundary: Analysts cannot access cases assigned exclusively to another analyst."""
    if actor_role == UserRole.ADMIN.value:
        return
    if case.assigned_to is None or case.assigned_to == actor or case.created_by == actor:
        return
    _audit_denied(
        db,
        actor=actor,
        actor_role=actor_role,
        entity_type="investigation_case",
        entity_id=case.case_reference,
        reason="horizontal_case_access_denied",
        request_id=request_id,
    )
    raise ForbiddenError(
        f"Access denied: case '{case.case_reference}' is assigned to another investigator.",
        error_code="case_access_denied",
    )


def _can_view_sensitive(case: InvestigationCase, actor: str, actor_role: str) -> bool:
    return actor_role == UserRole.ADMIN.value or case.assigned_to == actor or case.created_by == actor


def _get_case_or_404(db: Session, case_id: int) -> InvestigationCase:
    case = db.get(InvestigationCase, case_id)
    if case is None:
        raise NotFoundError(f"Investigation case #{case_id} was not found.", error_code="case_not_found")
    return case


def _validate_active_user(db: Session, username: str) -> User:
    clean = username.strip().lower()
    user = db.execute(select(User).where(User.username == clean)).scalar_one_or_none()
    if user is None:
        raise ValidationFailedError(f"Assignee user '{username}' does not exist.", error_code="assignee_not_found")
    if not user.is_active:
        raise ValidationFailedError(f"Assignee user '{username}' is inactive.", error_code="assignee_inactive")
    return user


def _compute_sla(case: InvestigationCase, now: datetime | None = None) -> dict[str, Any]:
    ref_now = now or _utc_now_dt()
    opened = _parse_utc(case.opened_at)
    due = _parse_utc(case.due_at)
    last_act = _parse_utc(case.last_activity_at)
    total_window_sec = max((due - opened).total_seconds(), 1.0)
    age_hours = round(max((ref_now - opened).total_seconds(), 0.0) / 3600.0, 2)
    idle_hours = round(max((ref_now - last_act).total_seconds(), 0.0) / 3600.0, 2)

    if case.status in ("RESOLVED", "CLOSED"):
        end_ts = _parse_utc(case.resolved_at or case.closed_at or case.updated_at)
        met = end_ts <= due
        return {
            "target_hours": SLA_HOURS_BY_PRIORITY.get(case.priority, 72),
            "sla_basis": "elapsed_calendar_hours_utc",
            "due_at": case.due_at,
            "time_remaining_seconds": 0,
            "time_remaining_hours": 0.0,
            "is_overdue": not met,
            "sla_status": "MET" if met else "CLOSED_LATE",
            "case_age_hours": age_hours,
            "hours_since_last_activity": idle_hours,
        }

    exact_rem_sec = (due - ref_now).total_seconds()
    rem_sec = int(exact_rem_sec)
    is_overdue = exact_rem_sec < 0
    if is_overdue:
        sla_status = "OVERDUE"
    elif exact_rem_sec <= 0.25 * total_window_sec:
        sla_status = "AT_RISK"
    else:
        sla_status = "ON_TRACK"
    return {
        "target_hours": SLA_HOURS_BY_PRIORITY.get(case.priority, 72),
        "sla_basis": "elapsed_calendar_hours_utc",
        "due_at": case.due_at,
        "time_remaining_seconds": rem_sec,
        "time_remaining_hours": round(rem_sec / 3600.0, 2),
        "is_overdue": is_overdue,
        "sla_status": sla_status,
        "case_age_hours": age_hours,
        "hours_since_last_activity": idle_hours,
    }


def _bump_case_version(
    db: Session,
    case: InvestigationCase,
    *,
    expected_version: int | None,
    updates: dict[str, Any],
) -> None:
    """Optimistic concurrency update preventing silent simultaneous overwrites."""
    target_ver = expected_version if expected_version is not None else case.version_number
    if expected_version is not None and expected_version != case.version_number:
        raise ConflictError(
            f"Case '{case.case_reference}' was modified concurrently (expected v{expected_version}, current v{case.version_number}).",
            error_code="case_version_conflict",
            details={"expected_version": expected_version, "current_version": case.version_number},
        )
    stmt = (
        update(InvestigationCase)
        .where(
            InvestigationCase.id == case.id,
            InvestigationCase.version_number == target_ver,
        )
        .values(**updates, version_number=target_ver + 1)
    )
    res = db.execute(stmt)
    if res.rowcount != 1:
        db.rollback()
        raise ConflictError(
            f"Concurrent update conflict detected on case '{case.case_reference}'. Reload and retry.",
            error_code="case_version_conflict",
            details={"expected_version": target_ver},
        )
    db.refresh(case)


def _generate_case_reference(db: Session) -> str:
    max_id = db.execute(select(func.coalesce(func.max(InvestigationCase.id), 0))).scalar_one()
    return f"RR-CASE-{int(max_id) + 1:06d}"


def _generate_evidence_reference(db: Session) -> str:
    max_id = db.execute(select(func.coalesce(func.max(InvestigationEvidence.id), 0))).scalar_one()
    return f"EVD-{int(max_id) + 1:06d}"


def _compute_evidence_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _serialize_case(
    case: InvestigationCase,
    *,
    risk_snap: RiskSnapshot | None = None,
    anom_res: AnomalyResult | None = None,
    feat_snap: FeatureSnapshot | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    sla = _compute_sla(case, now=now)
    return {
        "id": case.id,
        "case_reference": case.case_reference,
        "customer_id": case.customer_id,
        "title": case.title,
        "description": case.description,
        "case_type": case.case_type,
        "priority": case.priority,
        "status": case.status,
        "assigned_to": case.assigned_to,
        "created_by": case.created_by,
        "created_at": case.created_at,
        "updated_at": case.updated_at,
        "opened_at": case.opened_at,
        "last_activity_at": case.last_activity_at,
        "due_at": case.due_at,
        "resolved_at": case.resolved_at,
        "closed_at": case.closed_at,
        "closure_outcome": case.closure_outcome,
        "closure_summary": case.closure_summary,
        "duplicate_override_reason": case.duplicate_override_reason,
        "version_number": case.version_number,
        "reopen_count": case.reopen_count,
        "source_type": case.source_type,
        "source_reference": case.source_reference,
        "risk_snapshot_id": case.risk_snapshot_id,
        "anomaly_result_id": case.anomaly_result_id,
        "feature_snapshot_id": case.feature_snapshot_id,
        "assessment_as_of": case.assessment_as_of,
        "rule_method_version": case.rule_method_version,
        "anomaly_model_version": case.anomaly_model_version,
        "feature_version": case.feature_version,
        "sla": sla,
        "assessment_summary": {
            "risk_score": int(risk_snap.score) if risk_snap else None,
            "risk_band": risk_snap.category if risk_snap else None,
            "assessment_status": derive_assessment_status(risk_snap.observation_status) if risk_snap else None,
            "anomaly_score": round(anom_res.anomaly_score, 2) if anom_res else None,
            "anomaly_flag": bool(anom_res.anomaly_flag) if anom_res else None,
            "anomaly_rank": anom_res.anomaly_rank if anom_res else None,
            "feature_observation_status": feat_snap.observation_status if feat_snap else None,
            "disclaimer": "Automated scores are prioritization indicators only, NOT fraud verdicts.",
        },
        "allowed_next_statuses": sorted(ALLOWED_TRANSITIONS.get(case.status, set())),
    }


def _validate_internal_evidence_ref(
    db: Session,
    *,
    customer_id: str,
    evidence_type: str,
    source_reference: str,
) -> dict[str, Any]:
    """Validate internal evidence references resolve to real DB records belonging to this customer (where applicable)."""
    ref = source_reference.strip()
    if evidence_type == "RISK_RULE":
        try:
            snap_id = int(ref.replace("risk_snapshot:", ""))
        except ValueError as exc:
            raise ValidationFailedError(f"Invalid RISK_RULE reference '{ref}'. Expected integer risk_snapshot ID.", error_code="invalid_evidence_reference") from exc
        snap = db.get(RiskSnapshot, snap_id)
        if snap is None or snap.customer_id != customer_id:
            raise NotFoundError(f"Risk snapshot '{ref}' not found for customer '{customer_id}'.", error_code="evidence_reference_not_found")
        return {"resolved": True, "table": "risk_snapshots", "id": snap.id, "as_of": snap.as_of, "score": snap.score, "band": snap.category}

    if evidence_type == "ANOMALY_RESULT":
        try:
            aid = int(ref.replace("anomaly_result:", ""))
        except ValueError as exc:
            raise ValidationFailedError(f"Invalid ANOMALY_RESULT reference '{ref}'. Expected integer anomaly_result ID.", error_code="invalid_evidence_reference") from exc
        ar = db.get(AnomalyResult, aid)
        if ar is None or ar.customer_id != customer_id:
            raise NotFoundError(f"Anomaly result '{ref}' not found for customer '{customer_id}'.", error_code="evidence_reference_not_found")
        return {"resolved": True, "table": "anomaly_results", "id": ar.id, "as_of": ar.as_of, "anomaly_score": ar.anomaly_score, "anomaly_flag": ar.anomaly_flag}

    if evidence_type == "FEATURE_SNAPSHOT":
        try:
            fid = int(ref.replace("feature_snapshot:", ""))
        except ValueError as exc:
            raise ValidationFailedError(f"Invalid FEATURE_SNAPSHOT reference '{ref}'. Expected integer feature_snapshot ID.", error_code="invalid_evidence_reference") from exc
        fs = db.get(FeatureSnapshot, fid)
        if fs is None or fs.customer_id != customer_id:
            raise NotFoundError(f"Feature snapshot '{ref}' not found for customer '{customer_id}'.", error_code="evidence_reference_not_found")
        return {"resolved": True, "table": "feature_snapshots", "id": fs.id, "as_of": fs.as_of, "observation_status": fs.observation_status}

    if evidence_type == "LOGIN_ACTIVITY":
        le = db.get(LoginEvent, ref)
        if le is None or le.customer_id != customer_id:
            raise NotFoundError(f"Login event '{ref}' not found for customer '{customer_id}'.", error_code="evidence_reference_not_found")
        return {"resolved": True, "table": "login_events", "event_id": le.event_id, "event_timestamp": le.event_timestamp, "login_status": le.login_status}

    if evidence_type == "TRANSACTION_PATTERN":
        tx = db.get(Transaction, ref)
        if tx is None or tx.customer_id != customer_id:
            raise NotFoundError(f"Transaction '{ref}' not found for customer '{customer_id}'.", error_code="evidence_reference_not_found")
        return {"resolved": True, "table": "transactions", "transaction_id": tx.transaction_id, "amount": str(tx.amount), "currency": tx.currency, "status": tx.status}

    if evidence_type in ("DEVICE_ACTIVITY", "SHARED_DEVICE"):
        dv = db.get(Device, ref)
        if dv is None:
            raise NotFoundError(f"Device '{ref}' was not found.", error_code="evidence_reference_not_found")
        linked = dv.customer_id == customer_id
        if not linked:
            has_login = db.execute(
                select(LoginEvent.event_id).where(LoginEvent.customer_id == customer_id, LoginEvent.device_id == dv.device_id).limit(1)
            ).scalar_one_or_none()
            has_txn = (
                None
                if has_login
                else db.execute(
                    select(Transaction.transaction_id).where(Transaction.customer_id == customer_id, Transaction.device_id == dv.device_id).limit(1)
                ).scalar_one_or_none()
            )
            linked = bool(has_login or has_txn)
        if not linked:
            raise ValidationFailedError(
                f"Device '{ref}' is not associated with customer '{customer_id}'.",
                error_code="unrelated_device_evidence",
            )
        return {"resolved": True, "table": "devices", "device_id": dv.device_id, "device_type": dv.device_type, "is_emulator": dv.is_emulator, "associated_with_customer": True}

    if evidence_type == "EXTERNAL_REFERENCE":
        return {
            "resolved": False,
            "external_content_verified": False,
            "verification_note": "External reference content has not been independently verified by RiskRadar.",
        }

    return {"resolved": True, "external_or_manual": True}


def _batch_load_refs(
    db: Session,
    cases: list[InvestigationCase],
) -> tuple[dict[int, RiskSnapshot], dict[int, AnomalyResult], dict[int, FeatureSnapshot]]:
    r_ids = {c.risk_snapshot_id for c in cases if c.risk_snapshot_id is not None}
    a_ids = {c.anomaly_result_id for c in cases if c.anomaly_result_id is not None}
    f_ids = {c.feature_snapshot_id for c in cases if c.feature_snapshot_id is not None}
    r_map = {r.id: r for r in db.execute(select(RiskSnapshot).where(RiskSnapshot.id.in_(r_ids))).scalars().all()} if r_ids else {}
    a_map = {a.id: a for a in db.execute(select(AnomalyResult).where(AnomalyResult.id.in_(a_ids))).scalars().all()} if a_ids else {}
    f_map = {f.id: f for f in db.execute(select(FeatureSnapshot).where(FeatureSnapshot.id.in_(f_ids))).scalars().all()} if f_ids else {}
    return r_map, a_map, f_map


# ---------------------------------------------------------------------------
# Case creation, retrieval, update
# ---------------------------------------------------------------------------
def create_case(
    db: Session,
    *,
    customer_id: str,
    title: str,
    description: str,
    case_type: str,
    priority: str,
    initial_rationale: str,
    source_type: str = "MANUAL",
    source_reference: str | None = None,
    assigned_to: str | None = None,
    risk_snapshot_id: int | None = None,
    anomaly_result_id: int | None = None,
    feature_snapshot_id: int | None = None,
    allow_duplicate: bool = False,
    duplicate_override_reason: str | None = None,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    clean_title = _require_text(title, "title")
    clean_desc = _require_text(description, "description")
    clean_rationale = _require_text(initial_rationale, "initial_rationale")
    ctype = case_type.strip().upper()
    prio = priority.strip().upper()
    stype = source_type.strip().upper()

    if ctype not in CASE_TYPES:
        raise ValidationFailedError(f"Invalid case_type '{case_type}'. Allowed: {', '.join(CASE_TYPES)}", error_code="invalid_case_type")
    if prio not in CASE_PRIORITIES:
        raise ValidationFailedError(f"Invalid priority '{priority}'. Allowed: {', '.join(CASE_PRIORITIES)}", error_code="invalid_priority")
    if stype not in CASE_SOURCE_TYPES:
        raise ValidationFailedError(f"Invalid source_type '{source_type}'. Allowed: {', '.join(CASE_SOURCE_TYPES)}", error_code="invalid_source_type")

    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    assignee_username: str | None = None
    if assigned_to:
        user_obj = _validate_active_user(db, assigned_to)
        if actor_role != UserRole.ADMIN.value and user_obj.username != actor:
            _audit_denied(
                db,
                actor=actor,
                actor_role=actor_role,
                entity_type="investigation_case",
                entity_id=None,
                reason="analyst_cannot_assign_other_user_on_create",
                request_id=request_id,
            )
            raise ForbiddenError("Analysts may only leave a new case unassigned or self-assign it.", error_code="assignment_forbidden")
        assignee_username = user_obj.username

    # Validate assessment references belong to this customer
    risk_snap: RiskSnapshot | None = None
    anom_res: AnomalyResult | None = None
    feat_snap: FeatureSnapshot | None = None
    if risk_snapshot_id is not None:
        risk_snap = db.get(RiskSnapshot, risk_snapshot_id)
        if risk_snap is None or risk_snap.customer_id != customer_id:
            raise ValidationFailedError(f"Risk snapshot #{risk_snapshot_id} does not exist for '{customer_id}'.", error_code="invalid_risk_snapshot")
    if anomaly_result_id is not None:
        anom_res = db.get(AnomalyResult, anomaly_result_id)
        if anom_res is None or anom_res.customer_id != customer_id:
            raise ValidationFailedError(f"Anomaly result #{anomaly_result_id} does not exist for '{customer_id}'.", error_code="invalid_anomaly_result")
    if feature_snapshot_id is not None:
        feat_snap = db.get(FeatureSnapshot, feature_snapshot_id)
        if feat_snap is None or feat_snap.customer_id != customer_id:
            raise ValidationFailedError(f"Feature snapshot #{feature_snapshot_id} does not exist for '{customer_id}'.", error_code="invalid_feature_snapshot")

    # Validate cross-snapshot temporal & linkage compatibility
    if risk_snap is not None and feat_snap is not None:
        if risk_snap.as_of != feat_snap.as_of or risk_snap.feature_snapshot_id != feat_snap.id:
            raise ValidationFailedError(
                f"Risk snapshot #{risk_snap.id} ({risk_snap.as_of}) is incompatible with feature snapshot #{feat_snap.id} ({feat_snap.as_of}).",
                error_code="incompatible_assessment_snapshots",
            )
    if anom_res is not None and feat_snap is not None:
        if anom_res.as_of != feat_snap.as_of or anom_res.feature_snapshot_id != feat_snap.id:
            raise ValidationFailedError(
                f"Anomaly result #{anom_res.id} ({anom_res.as_of}) is incompatible with feature snapshot #{feat_snap.id} ({feat_snap.as_of}).",
                error_code="incompatible_assessment_snapshots",
            )
    if risk_snap is not None and anom_res is not None and risk_snap.as_of != anom_res.as_of:
        raise ValidationFailedError(
            f"Risk snapshot #{risk_snap.id} ({risk_snap.as_of}) and anomaly result #{anom_res.id} ({anom_res.as_of}) have mismatched as_of cutoffs.",
            error_code="incompatible_assessment_snapshots",
        )

    # Auto-resolve matching feature_snapshot from risk/anomaly if not explicitly passed
    if feat_snap is None and risk_snap is not None:
        feat_snap = db.get(FeatureSnapshot, risk_snap.feature_snapshot_id)
    elif feat_snap is None and anom_res is not None:
        feat_snap = db.get(FeatureSnapshot, anom_res.feature_snapshot_id)

    # Duplicate non-closed case safeguard
    active_dups = db.execute(
        select(InvestigationCase)
        .where(
            InvestigationCase.customer_id == customer_id,
            InvestigationCase.status != "CLOSED",
        )
        .order_by(InvestigationCase.created_at.desc())
    ).scalars().all()
    clean_override: str | None = None
    if active_dups:
        if not allow_duplicate:
            raise ConflictError(
                f"{len(active_dups)} non-closed investigation case(s) already exist for '{customer_id}'. "
                "Provide allow_duplicate=true with duplicate_override_reason to proceed.",
                error_code="duplicate_active_case",
                details={
                    "existing_cases": [
                        {"id": d.id, "case_reference": d.case_reference, "status": d.status, "priority": d.priority, "assigned_to": d.assigned_to}
                        for d in active_dups
                    ]
                },
            )
        clean_override = _require_text(duplicate_override_reason, "duplicate_override_reason")

    now_dt = _utc_now_dt()
    now_iso = _fmt_utc(now_dt)
    due_iso = _fmt_utc(now_dt + timedelta(hours=SLA_HOURS_BY_PRIORITY[prio]))

    assessment_as_of = (
        risk_snap.as_of if risk_snap else (anom_res.as_of if anom_res else (feat_snap.as_of if feat_snap else None))
    )

    last_err: Exception | None = None
    for _attempt in range(5):
        case_ref = _generate_case_reference(db)
        case = InvestigationCase(
            case_reference=case_ref,
            customer_id=customer_id,
            title=clean_title,
            description=clean_desc,
            case_type=ctype,
            priority=prio,
            status="OPEN",
            assigned_to=assignee_username,
            created_by=actor,
            created_at=now_iso,
            updated_at=now_iso,
            opened_at=now_iso,
            last_activity_at=now_iso,
            due_at=due_iso,
            version_number=1,
            reopen_count=0,
            source_type=stype,
            source_reference=(source_reference or "").strip() or None,
            risk_snapshot_id=risk_snap.id if risk_snap else None,
            anomaly_result_id=anom_res.id if anom_res else None,
            feature_snapshot_id=feat_snap.id if feat_snap else None,
            assessment_as_of=assessment_as_of,
            rule_method_version=risk_snap.method_version if risk_snap else None,
            anomaly_model_version=anom_res.model_version if anom_res else None,
            feature_version=feat_snap.feature_version if feat_snap else None,
            duplicate_override_reason=clean_override,
        )
        try:
            db.add(case)
            db.flush()

            db.add(
                InvestigationStatusHistory(
                    case_id=case.id,
                    previous_status=None,
                    new_status="OPEN",
                    changed_by=actor,
                    changed_at=now_iso,
                    reason=clean_rationale,
                    note=f"Case opened ({stype})." + (f" Duplicate override: {clean_override}" if clean_override else ""),
                    request_id=request_id,
                )
            )
            if assignee_username is not None:
                db.add(
                    InvestigationAssignmentHistory(
                        case_id=case.id,
                        previous_assignee=None,
                        new_assignee=assignee_username,
                        assigned_by=actor,
                        assigned_at=now_iso,
                        reason="Initial assignment at case creation.",
                        request_id=request_id,
                    )
                )

            # Auto-link immutable assessment snapshots as structured evidence records
            for ev_type, ref_id, s_type, s_title, s_desc in [
                (
                    "RISK_RULE",
                    risk_snap.id if risk_snap else None,
                    "risk_snapshots",
                    f"Initial Rule Assessment ({risk_snap.method_version})" if risk_snap else "",
                    f"Captured score={risk_snap.score}/100 ({risk_snap.category}) as of {risk_snap.as_of}." if risk_snap else "",
                ),
                (
                    "ANOMALY_RESULT",
                    anom_res.id if anom_res else None,
                    "anomaly_results",
                    f"Initial Anomaly Result ({anom_res.model_version})" if anom_res else "",
                    f"Captured anomaly_score={anom_res.anomaly_score:.2f} (flag={anom_res.anomaly_flag}) as of {anom_res.as_of}." if anom_res else "",
                ),
                (
                    "FEATURE_SNAPSHOT",
                    feat_snap.id if feat_snap else None,
                    "feature_snapshots",
                    f"Initial Feature Snapshot ({feat_snap.feature_version})" if feat_snap else "",
                    f"Observation status={feat_snap.observation_status} as of {feat_snap.as_of}." if feat_snap else "",
                ),
            ]:
                if ref_id is None:
                    continue
                ev_ref = _generate_evidence_reference(db)
                meta = {"auto_linked_on_creation": True, "source_table": s_type, "source_id": ref_id}
                db.add(
                    InvestigationEvidence(
                        case_id=case.id,
                        evidence_reference=ev_ref,
                        evidence_type=ev_type,
                        title=s_title,
                        description=s_desc,
                        source_type=s_type,
                        source_reference=str(ref_id),
                        captured_at=assessment_as_of or now_iso,
                        recorded_at=now_iso,
                        recorded_by=actor,
                        integrity_hash=_compute_evidence_hash({"type": ev_type, "ref": str(ref_id), "case": case.case_reference, "meta": meta}),
                        metadata_json=json.dumps(meta, sort_keys=True),
                        is_sensitive=False,
                    )
                )
                db.flush()

            record_audit(
                db,
                action="CASE_CREATED",
                actor=actor,
                actor_role=actor_role,
                entity_type="investigation_case",
                entity_id=case.case_reference,
                details={
                    "customer_id": customer_id,
                    "priority": prio,
                    "case_type": ctype,
                    "source_type": stype,
                    "assigned_to": assignee_username,
                    "risk_snapshot_id": case.risk_snapshot_id,
                    "anomaly_result_id": case.anomaly_result_id,
                    "duplicate_override": bool(clean_override),
                },
                request_id=request_id,
            )
            db.commit()
            db.refresh(case)
            return _serialize_case(case, risk_snap=risk_snap, anom_res=anom_res, feat_snap=feat_snap, now=now_dt)
        except IntegrityError as exc:
            db.rollback()
            last_err = exc
            continue
        except Exception:
            db.rollback()
            raise
    raise ConflictError("Could not allocate a unique case reference due to concurrent writes.", error_code="case_ref_conflict", details={"error": str(last_err)})


def get_case_detail(
    db: Session,
    case_id: int,
    *,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)

    risk_snap = db.get(RiskSnapshot, case.risk_snapshot_id) if case.risk_snapshot_id else None
    anom_res = db.get(AnomalyResult, case.anomaly_result_id) if case.anomaly_result_id else None
    feat_snap = db.get(FeatureSnapshot, case.feature_snapshot_id) if case.feature_snapshot_id else None

    reasons: list[dict[str, Any]] = []
    if risk_snap is not None:
        r_rows = db.execute(select(RiskReason).where(RiskReason.risk_snapshot_id == risk_snap.id).order_by(RiskReason.points.desc())).scalars().all()
        for r in r_rows:
            ev_meta = json.loads(r.evidence_json) if r.evidence_json else {}
            reasons.append(
                {
                    "rule_id": ev_meta.get("rule_id", r.reason_code),
                    "reason_code": r.reason_code,
                    "label": r.label,
                    "points": r.points,
                    "severity": r.severity,
                    "description": r.description,
                    "observed_value": ev_meta.get("observed_value"),
                    "threshold": ev_meta.get("threshold"),
                    "observation_window": ev_meta.get("observation_window"),
                    "evidence": ev_meta,
                }
            )

    customer = db.get(Customer, case.customer_id)
    existing_case_count = db.execute(
        select(func.count()).select_from(InvestigationCase).where(InvestigationCase.customer_id == case.customer_id)
    ).scalar_one()

    base = _serialize_case(case, risk_snap=risk_snap, anom_res=anom_res, feat_snap=feat_snap)
    base["customer_context"] = {
        "customer_id": customer.customer_id if customer else case.customer_id,
        "account_status": customer.account_status if customer else None,
        "country": customer.country if customer else None,
        "legacy_blocked": bool(customer.legacy_blocked) if customer else False,
        "legacy_blocked_note": "Unverified historical flag; contributes 0 risk points.",
        "total_cases_for_customer": int(existing_case_count),
    }
    base["evidence_workspace"] = {
        "rule_based_evidence": {
            "available": risk_snap is not None,
            "snapshot_id": risk_snap.id if risk_snap else None,
            "as_of": risk_snap.as_of if risk_snap else None,
            "method_version": risk_snap.method_version if risk_snap else None,
            "score": int(risk_snap.score) if risk_snap else None,
            "band": risk_snap.category if risk_snap else None,
            "assessment_status": derive_assessment_status(risk_snap.observation_status) if risk_snap else None,
            "reasons": reasons,
        },
        "anomaly_evidence": {
            "available": anom_res is not None,
            "result_id": anom_res.id if anom_res else None,
            "as_of": anom_res.as_of if anom_res else None,
            "model_version": anom_res.model_version if anom_res else None,
            "training_cutoff": anom_res.training_cutoff if anom_res else None,
            "feature_version": anom_res.feature_version if anom_res else None,
            "anomaly_score": round(anom_res.anomaly_score, 2) if anom_res else None,
            "anomaly_flag": bool(anom_res.anomaly_flag) if anom_res else None,
            "anomaly_rank": anom_res.anomaly_rank if anom_res else None,
            "percentile": round(anom_res.percentile, 2) if anom_res else None,
            "feature_deviations": json.loads(anom_res.feature_deviations_json) if anom_res else [],
            "limitation": "Anomaly score reflects relative statistical unusualness, NOT fraud probability or causal explanation.",
        },
        "behavioural_evidence": {
            "available": feat_snap is not None,
            "snapshot_id": feat_snap.id if feat_snap else None,
            "as_of": feat_snap.as_of if feat_snap else None,
            "feature_version": feat_snap.feature_version if feat_snap else None,
            "observation_status": feat_snap.observation_status if feat_snap else "missing_snapshot",
            "features": json.loads(feat_snap.features_json) if feat_snap else None,
            "missing_data_flags": json.loads(feat_snap.missing_data_flags_json) if feat_snap else ["feature_snapshot_unavailable"],
        },
    }
    return base


def update_case(
    db: Session,
    case_id: int,
    *,
    title: str | None = None,
    description: str | None = None,
    case_type: str | None = None,
    priority: str | None = None,
    expected_version: int | None = None,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)
    if case.status == "CLOSED":
        raise ValidationFailedError("Closed cases cannot be edited directly. Reopen the case first.", error_code="case_is_closed")

    updates: dict[str, Any] = {}
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    if title is not None:
        clean = _require_text(title, "title")
        before["title"], after["title"] = case.title, clean
        updates["title"] = clean
    if description is not None:
        clean = _require_text(description, "description")
        before["description"], after["description"] = case.description[:100], clean[:100]
        updates["description"] = clean
    if case_type is not None:
        ct = case_type.strip().upper()
        if ct not in CASE_TYPES:
            raise ValidationFailedError(f"Invalid case_type '{case_type}'.", error_code="invalid_case_type")
        before["case_type"], after["case_type"] = case.case_type, ct
        updates["case_type"] = ct
    if priority is not None:
        pr = priority.strip().upper()
        if pr not in CASE_PRIORITIES:
            raise ValidationFailedError(f"Invalid priority '{priority}'.", error_code="invalid_priority")
        before["priority"], after["priority"] = case.priority, pr
        updates["priority"] = pr

    if not updates:
        raise ValidationFailedError("No valid fields provided for update.", error_code="empty_update")

    now_iso = _fmt_utc(_utc_now_dt())
    updates["updated_at"] = now_iso
    updates["last_activity_at"] = now_iso
    try:
        _bump_case_version(db, case, expected_version=expected_version, updates=updates)
        record_audit(
            db,
            action="CASE_UPDATED",
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case",
            entity_id=case.case_reference,
            details={"before": before, "after": after, "version_number": case.version_number},
            request_id=request_id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    r_map, a_map, f_map = _batch_load_refs(db, [case])
    return _serialize_case(case, risk_snap=r_map.get(case.risk_snapshot_id), anom_res=a_map.get(case.anomaly_result_id), feat_snap=f_map.get(case.feature_snapshot_id))


# ---------------------------------------------------------------------------
# Controlled State Machine Transitions & Reopen
# ---------------------------------------------------------------------------
def transition_case_status(
    db: Session,
    case_id: int,
    *,
    new_status: str,
    reason: str,
    note: str | None = None,
    closure_outcome: str | None = None,
    closure_summary: str | None = None,
    expected_version: int | None = None,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)

    target = new_status.strip().upper()
    clean_reason = _require_text(reason, "reason")
    if target not in CASE_STATUSES:
        raise ValidationFailedError(f"Invalid status '{new_status}'.", error_code="invalid_case_status")

    prev = case.status
    allowed = ALLOWED_TRANSITIONS.get(prev, set())
    if target not in allowed:
        raise ValidationFailedError(
            f"Transition from '{prev}' to '{target}' is not allowed. Permitted next statuses: {sorted(allowed) or 'use /reopen'}.",
            error_code="invalid_status_transition",
            details={"current_status": prev, "requested_status": target, "allowed": sorted(allowed)},
        )

    now_iso = _fmt_utc(_utc_now_dt())
    updates: dict[str, Any] = {"status": target, "updated_at": now_iso, "last_activity_at": now_iso}
    audit_action = "CASE_STATUS_CHANGED"

    if target == "ESCALATED":
        audit_action = "CASE_ESCALATED"

    if target == "RESOLVED":
        decision_count = db.execute(
            select(func.count()).select_from(InvestigationDecision).where(InvestigationDecision.case_id == case.id)
        ).scalar_one()
        if decision_count == 0:
            raise ValidationFailedError(
                "A case cannot be RESOLVED without a recorded human decision, findings, rationale, and supporting evidence (or no-evidence explanation).",
                error_code="decision_required_for_resolution",
            )
        updates["resolved_at"] = now_iso
        audit_action = "CASE_RESOLVED"

    if target == "CLOSED":
        if prev == "OPEN" and actor_role != UserRole.ADMIN.value:
            _audit_denied(
                db,
                actor=actor,
                actor_role=actor_role,
                entity_type="investigation_case",
                entity_id=case.case_reference,
                reason="analyst_cannot_direct_close_open_case",
                request_id=request_id,
            )
            raise ForbiddenError("Closing directly from OPEN requires Administrator authorization.", error_code="direct_close_forbidden")
        decision_count = db.execute(
            select(func.count()).select_from(InvestigationDecision).where(InvestigationDecision.case_id == case.id)
        ).scalar_one()
        if decision_count == 0:
            raise ValidationFailedError(
                "A case cannot be CLOSED without at least one recorded human investigation decision.",
                error_code="decision_required_for_closure",
            )
        clean_outcome = _require_text(closure_outcome, "closure_outcome").upper()
        if clean_outcome not in ALLOWED_CLOSURE_OUTCOMES:
            raise ValidationFailedError(
                f"Invalid closure_outcome '{closure_outcome}'. Allowed: {', '.join(ALLOWED_CLOSURE_OUTCOMES)}",
                error_code="invalid_closure_outcome",
            )
        clean_summary = _require_text(closure_summary, "closure_summary")
        updates["closure_outcome"] = clean_outcome
        updates["closure_summary"] = clean_summary
        updates["closed_at"] = now_iso
        if not case.resolved_at:
            updates["resolved_at"] = now_iso
        audit_action = "CASE_CLOSED"

    try:
        _bump_case_version(db, case, expected_version=expected_version, updates=updates)
        db.add(
            InvestigationStatusHistory(
                case_id=case.id,
                previous_status=prev,
                new_status=target,
                changed_by=actor,
                changed_at=now_iso,
                reason=clean_reason,
                note=(note or "").strip() or None,
                request_id=request_id,
            )
        )
        record_audit(
            db,
            action=audit_action,
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case",
            entity_id=case.case_reference,
            details={
                "previous_status": prev,
                "new_status": target,
                "reason": clean_reason,
                "closure_outcome": updates.get("closure_outcome"),
                "version_number": case.version_number,
            },
            request_id=request_id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    r_map, a_map, f_map = _batch_load_refs(db, [case])
    return _serialize_case(case, risk_snap=r_map.get(case.risk_snapshot_id), anom_res=a_map.get(case.anomaly_result_id), feat_snap=f_map.get(case.feature_snapshot_id))


def reopen_case(
    db: Session,
    case_id: int,
    *,
    reason: str,
    note: str | None = None,
    expected_version: int | None = None,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    if actor_role != UserRole.ADMIN.value:
        _audit_denied(
            db,
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case",
            entity_id=case.case_reference,
            reason="unauthorized_case_reopen",
            request_id=request_id,
        )
        raise ForbiddenError("Reopening a RESOLVED or CLOSED case requires Administrator authorization.", error_code="reopen_forbidden")

    if case.status not in ("RESOLVED", "CLOSED"):
        raise ValidationFailedError(
            f"Only RESOLVED or CLOSED cases can be reopened (current status: {case.status}).",
            error_code="invalid_reopen_state",
        )
    clean_reason = _require_text(reason, "reason")
    prev = case.status
    now_iso = _fmt_utc(_utc_now_dt())

    try:
        _bump_case_version(
            db,
            case,
            expected_version=expected_version,
            updates={
                "status": "IN_PROGRESS",
                "reopen_count": case.reopen_count + 1,
                "updated_at": now_iso,
                "last_activity_at": now_iso,
            },
        )
        db.add(
            InvestigationStatusHistory(
                case_id=case.id,
                previous_status=prev,
                new_status="IN_PROGRESS",
                changed_by=actor,
                changed_at=now_iso,
                reason=clean_reason,
                note=(note or "").strip() or f"Reopened from {prev}.",
                request_id=request_id,
            )
        )
        record_audit(
            db,
            action="CASE_REOPENED",
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case",
            entity_id=case.case_reference,
            details={"previous_status": prev, "new_status": "IN_PROGRESS", "reason": clean_reason, "reopen_count": case.reopen_count},
            request_id=request_id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    r_map, a_map, f_map = _batch_load_refs(db, [case])
    return _serialize_case(case, risk_snap=r_map.get(case.risk_snapshot_id), anom_res=a_map.get(case.anomaly_result_id), feat_snap=f_map.get(case.feature_snapshot_id))


# ---------------------------------------------------------------------------
# Assignment & Unassignment
# ---------------------------------------------------------------------------
def assign_case(
    db: Session,
    case_id: int,
    *,
    assignee: str,
    reason: str,
    expected_version: int | None = None,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)
    clean_reason = _require_text(reason, "reason")
    target_user = _validate_active_user(db, assignee)

    if actor_role != UserRole.ADMIN.value:
        if case.assigned_to is not None and case.assigned_to != actor:
            _audit_denied(db, actor=actor, actor_role=actor_role, entity_type="investigation_case", entity_id=case.case_reference, reason="analyst_reassign_forbidden", request_id=request_id)
            raise ForbiddenError("Only Administrators can reassign another investigator's case.", error_code="reassign_forbidden")
        if target_user.username != actor:
            _audit_denied(db, actor=actor, actor_role=actor_role, entity_type="investigation_case", entity_id=case.case_reference, reason="analyst_assign_other_forbidden", request_id=request_id)
            raise ForbiddenError("Analysts may only self-assign unassigned cases.", error_code="assign_other_forbidden")

    prev = case.assigned_to
    now_iso = _fmt_utc(_utc_now_dt())
    try:
        _bump_case_version(
            db,
            case,
            expected_version=expected_version,
            updates={"assigned_to": target_user.username, "updated_at": now_iso, "last_activity_at": now_iso},
        )
        db.add(
            InvestigationAssignmentHistory(
                case_id=case.id,
                previous_assignee=prev,
                new_assignee=target_user.username,
                assigned_by=actor,
                assigned_at=now_iso,
                reason=clean_reason,
                request_id=request_id,
            )
        )
        action = "CASE_REASSIGNED" if prev is not None and prev != target_user.username else "CASE_ASSIGNED"
        record_audit(
            db,
            action=action,
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case",
            entity_id=case.case_reference,
            details={"previous_assignee": prev, "new_assignee": target_user.username, "reason": clean_reason},
            request_id=request_id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    r_map, a_map, f_map = _batch_load_refs(db, [case])
    return _serialize_case(case, risk_snap=r_map.get(case.risk_snapshot_id), anom_res=a_map.get(case.anomaly_result_id), feat_snap=f_map.get(case.feature_snapshot_id))


def unassign_case(
    db: Session,
    case_id: int,
    *,
    reason: str,
    expected_version: int | None = None,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    if actor_role != UserRole.ADMIN.value and case.assigned_to != actor:
        _audit_denied(db, actor=actor, actor_role=actor_role, entity_type="investigation_case", entity_id=case.case_reference, reason="unassign_forbidden", request_id=request_id)
        raise ForbiddenError("Only Administrators or the assigned analyst can unassign this case.", error_code="unassign_forbidden")
    clean_reason = _require_text(reason, "reason")
    prev = case.assigned_to
    now_iso = _fmt_utc(_utc_now_dt())
    try:
        _bump_case_version(
            db,
            case,
            expected_version=expected_version,
            updates={"assigned_to": None, "updated_at": now_iso, "last_activity_at": now_iso},
        )
        db.add(
            InvestigationAssignmentHistory(
                case_id=case.id,
                previous_assignee=prev,
                new_assignee=None,
                assigned_by=actor,
                assigned_at=now_iso,
                reason=clean_reason,
                request_id=request_id,
            )
        )
        record_audit(
            db,
            action="CASE_UNASSIGNED",
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case",
            entity_id=case.case_reference,
            details={"previous_assignee": prev, "reason": clean_reason},
            request_id=request_id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    r_map, a_map, f_map = _batch_load_refs(db, [case])
    return _serialize_case(case, risk_snap=r_map.get(case.risk_snapshot_id), anom_res=a_map.get(case.anomaly_result_id), feat_snap=f_map.get(case.feature_snapshot_id))


def list_assignments(db: Session, case_id: int, *, actor: str, actor_role: str) -> list[dict[str, Any]]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role)
    rows = db.execute(
        select(InvestigationAssignmentHistory)
        .where(InvestigationAssignmentHistory.case_id == case.id)
        .order_by(InvestigationAssignmentHistory.assigned_at.asc(), InvestigationAssignmentHistory.id.asc())
    ).scalars().all()
    return [
        {
            "id": r.id,
            "case_id": r.case_id,
            "previous_assignee": r.previous_assignee,
            "new_assignee": r.new_assignee,
            "assigned_by": r.assigned_by,
            "assigned_at": r.assigned_at,
            "reason": r.reason,
            "request_id": r.request_id,
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Notes & Immutable Corrections
# ---------------------------------------------------------------------------
def add_note(
    db: Session,
    case_id: int,
    *,
    note_type: str,
    content: str,
    is_sensitive: bool = False,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)
    if case.status == "CLOSED":
        raise ValidationFailedError("Cannot add notes to a CLOSED case. Reopen the case first.", error_code="case_is_closed")
    ntype = note_type.strip().upper()
    if ntype not in NOTE_TYPES:
        raise ValidationFailedError(f"Invalid note_type '{note_type}'. Allowed: {', '.join(NOTE_TYPES)}", error_code="invalid_note_type")
    clean_content = _require_text(content, "content")
    now_iso = _fmt_utc(_utc_now_dt())

    try:
        note = InvestigationNote(
            case_id=case.id,
            author_id=actor,
            note_type=ntype,
            content=clean_content,
            original_content=clean_content,
            is_edited=False,
            is_sensitive=bool(is_sensitive),
            created_at=now_iso,
            updated_at=now_iso,
        )
        db.add(note)
        case.last_activity_at = now_iso
        case.updated_at = now_iso
        db.flush()
        record_audit(
            db,
            action="CASE_NOTE_ADDED",
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case_note",
            entity_id=f"{case.case_reference}:note-{note.id}",
            details={"case_reference": case.case_reference, "note_type": ntype, "is_sensitive": bool(is_sensitive)},
            request_id=request_id,
        )
        db.commit()
        db.refresh(note)
    except Exception:
        db.rollback()
        raise
    return {
        "id": note.id,
        "case_id": note.case_id,
        "author_id": note.author_id,
        "note_type": note.note_type,
        "content": note.content,
        "original_content": note.original_content,
        "is_edited": note.is_edited,
        "is_sensitive": note.is_sensitive,
        "created_at": note.created_at,
        "updated_at": note.updated_at,
        "revisions": [],
    }


def correct_note(
    db: Session,
    case_id: int,
    note_id: int,
    *,
    new_content: str,
    correction_reason: str,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)
    if case.status == "CLOSED":
        raise ValidationFailedError("Cannot correct notes on a CLOSED case. Reopen the case first.", error_code="case_is_closed")
    note = db.get(InvestigationNote, note_id)
    if note is None or note.case_id != case.id:
        raise NotFoundError(f"Note #{note_id} not found on case '{case.case_reference}'.", error_code="note_not_found")
    if note.is_sensitive and not _can_view_sensitive(case, actor, actor_role):
        raise ForbiddenError("Not authorized to correct sensitive note.", error_code="sensitive_access_denied")

    clean_new = _require_text(new_content, "new_content")
    clean_reason = _require_text(correction_reason, "correction_reason")
    rev_num = int(db.execute(select(func.coalesce(func.max(InvestigationNoteRevision.revision_number), 0)).where(InvestigationNoteRevision.note_id == note.id)).scalar_one()) + 1
    now_iso = _fmt_utc(_utc_now_dt())

    try:
        rev = InvestigationNoteRevision(
            note_id=note.id,
            case_id=case.id,
            revision_number=rev_num,
            previous_content=note.content,
            new_content=clean_new,
            correction_reason=clean_reason,
            corrected_by=actor,
            corrected_at=now_iso,
        )
        db.add(rev)
        note.content = clean_new
        note.is_edited = True
        note.updated_at = now_iso
        case.last_activity_at = now_iso
        case.updated_at = now_iso
        db.flush()
        record_audit(
            db,
            action="CASE_NOTE_CORRECTED",
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case_note",
            entity_id=f"{case.case_reference}:note-{note.id}:rev-{rev_num}",
            details={"case_reference": case.case_reference, "note_id": note.id, "revision_number": rev_num, "reason": clean_reason},
            request_id=request_id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    revs = db.execute(select(InvestigationNoteRevision).where(InvestigationNoteRevision.note_id == note.id).order_by(InvestigationNoteRevision.revision_number.asc())).scalars().all()
    return {
        "id": note.id,
        "case_id": note.case_id,
        "author_id": note.author_id,
        "note_type": note.note_type,
        "content": note.content,
        "original_content": note.original_content,
        "is_edited": note.is_edited,
        "is_sensitive": note.is_sensitive,
        "created_at": note.created_at,
        "updated_at": note.updated_at,
        "revisions": [
            {
                "revision_number": r.revision_number,
                "previous_content": r.previous_content,
                "new_content": r.new_content,
                "correction_reason": r.correction_reason,
                "corrected_by": r.corrected_by,
                "corrected_at": r.corrected_at,
            }
            for r in revs
        ],
    }


def list_notes(db: Session, case_id: int, *, actor: str, actor_role: str) -> list[dict[str, Any]]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role)
    notes = db.execute(select(InvestigationNote).where(InvestigationNote.case_id == case.id).order_by(InvestigationNote.created_at.asc(), InvestigationNote.id.asc())).scalars().all()
    revs = db.execute(select(InvestigationNoteRevision).where(InvestigationNoteRevision.case_id == case.id).order_by(InvestigationNoteRevision.revision_number.asc())).scalars().all()
    rev_map: dict[int, list[dict[str, Any]]] = {}
    can_sens = _can_view_sensitive(case, actor, actor_role)
    for r in revs:
        rev_map.setdefault(r.note_id, []).append({
            "revision_number": r.revision_number,
            "previous_content": r.previous_content if can_sens else "[RESTRICTED]",
            "new_content": r.new_content if can_sens else "[RESTRICTED]",
            "correction_reason": r.correction_reason,
            "corrected_by": r.corrected_by,
            "corrected_at": r.corrected_at,
        })
    out = []
    for n in notes:
        masked = n.is_sensitive and not can_sens
        out.append({
            "id": n.id,
            "case_id": n.case_id,
            "author_id": n.author_id,
            "note_type": n.note_type,
            "content": "[RESTRICTED — Sensitive note]" if masked else n.content,
            "original_content": "[RESTRICTED]" if masked else n.original_content,
            "is_edited": n.is_edited,
            "is_sensitive": n.is_sensitive,
            "created_at": n.created_at,
            "updated_at": n.updated_at,
            "revisions": [] if masked else rev_map.get(n.id, []),
        })
    return out


# ---------------------------------------------------------------------------
# Structured Evidence
# ---------------------------------------------------------------------------
def add_evidence(
    db: Session,
    case_id: int,
    *,
    evidence_type: str,
    title: str,
    description: str,
    source_type: str,
    source_reference: str,
    captured_at: str | None = None,
    metadata: dict[str, Any] | None = None,
    is_sensitive: bool = False,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)
    if case.status == "CLOSED":
        raise ValidationFailedError("Cannot attach evidence to a CLOSED case. Reopen the case first.", error_code="case_is_closed")
    etype = evidence_type.strip().upper()
    if etype not in EVIDENCE_TYPES:
        raise ValidationFailedError(f"Invalid evidence_type '{evidence_type}'. Allowed: {', '.join(EVIDENCE_TYPES)}", error_code="invalid_evidence_type")
    clean_title = _require_text(title, "title")
    clean_desc = _require_text(description, "description")
    clean_stype = _require_text(source_type, "source_type")
    clean_ref = _require_text(source_reference, "source_reference")

    resolved_meta = _validate_internal_evidence_ref(
        db, customer_id=case.customer_id, evidence_type=etype, source_reference=clean_ref
    )
    now_iso = _fmt_utc(_utc_now_dt())
    cap_iso = _normalize_ts_or_422(captured_at, "captured_at") if captured_at else now_iso
    safe_user_meta = sanitize_dict(metadata or {})
    merged_meta = {**safe_user_meta, "resolution": resolved_meta}
    ev_ref = _generate_evidence_reference(db)
    ihash = _compute_evidence_hash({
        "case": case.case_reference,
        "evidence_reference": ev_ref,
        "type": etype,
        "source_type": clean_stype,
        "source_reference": clean_ref,
        "captured_at": cap_iso,
        "meta": merged_meta,
    })

    try:
        ev = InvestigationEvidence(
            case_id=case.id,
            evidence_reference=ev_ref,
            evidence_type=etype,
            title=clean_title,
            description=clean_desc,
            source_type=clean_stype,
            source_reference=clean_ref,
            captured_at=cap_iso,
            recorded_at=now_iso,
            recorded_by=actor,
            integrity_hash=ihash,
            metadata_json=json.dumps(merged_meta, sort_keys=True),
            is_sensitive=bool(is_sensitive),
        )
        db.add(ev)
        case.last_activity_at = now_iso
        case.updated_at = now_iso
        db.flush()
        record_audit(
            db,
            action="CASE_EVIDENCE_ADDED",
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case_evidence",
            entity_id=ev.evidence_reference,
            details={"case_reference": case.case_reference, "evidence_type": etype, "source_reference": clean_ref, "is_sensitive": bool(is_sensitive)},
            request_id=request_id,
        )
        db.commit()
        db.refresh(ev)
    except Exception:
        db.rollback()
        raise
    return _serialize_evidence(ev, redact=False)


def _serialize_evidence(ev: InvestigationEvidence, *, redact: bool) -> dict[str, Any]:
    if redact:
        return {
            "id": ev.id,
            "case_id": ev.case_id,
            "evidence_reference": ev.evidence_reference,
            "evidence_type": ev.evidence_type,
            "title": "[RESTRICTED — Sensitive evidence]",
            "description": "[RESTRICTED]",
            "source_type": ev.source_type,
            "source_reference": "[RESTRICTED]",
            "captured_at": ev.captured_at,
            "recorded_at": ev.recorded_at,
            "recorded_by": ev.recorded_by,
            "integrity_hash": ev.integrity_hash,
            "metadata": {},
            "is_sensitive": True,
        }
    return {
        "id": ev.id,
        "case_id": ev.case_id,
        "evidence_reference": ev.evidence_reference,
        "evidence_type": ev.evidence_type,
        "title": ev.title,
        "description": ev.description,
        "source_type": ev.source_type,
        "source_reference": ev.source_reference,
        "captured_at": ev.captured_at,
        "recorded_at": ev.recorded_at,
        "recorded_by": ev.recorded_by,
        "integrity_hash": ev.integrity_hash,
        "metadata": json.loads(ev.metadata_json) if ev.metadata_json else {},
        "is_sensitive": ev.is_sensitive,
    }


def list_evidence(db: Session, case_id: int, *, actor: str, actor_role: str) -> list[dict[str, Any]]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role)
    can_sens = _can_view_sensitive(case, actor, actor_role)
    rows = db.execute(select(InvestigationEvidence).where(InvestigationEvidence.case_id == case.id).order_by(InvestigationEvidence.recorded_at.asc(), InvestigationEvidence.id.asc())).scalars().all()
    return [_serialize_evidence(ev, redact=(ev.is_sensitive and not can_sens)) for ev in rows]


def get_evidence_detail(db: Session, case_id: int, evidence_id: int, *, actor: str, actor_role: str, request_id: str | None = None) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)
    ev = db.get(InvestigationEvidence, evidence_id)
    if ev is None or ev.case_id != case.id:
        raise NotFoundError(f"Evidence #{evidence_id} not found on case '{case.case_reference}'.", error_code="evidence_not_found")
    if ev.is_sensitive and not _can_view_sensitive(case, actor, actor_role):
        _audit_denied(db, actor=actor, actor_role=actor_role, entity_type="investigation_case_evidence", entity_id=ev.evidence_reference, reason="sensitive_evidence_denied", request_id=request_id)
        raise ForbiddenError("Not authorized to view sensitive evidence.", error_code="sensitive_evidence_denied")
    return _serialize_evidence(ev, redact=False)


# ---------------------------------------------------------------------------
# Human Decisions (Append-Only)
# ---------------------------------------------------------------------------
def record_decision(
    db: Session,
    case_id: int,
    *,
    decision: str,
    findings: str,
    rationale: str,
    supporting_evidence_references: list[str] | None = None,
    no_evidence_reason: str | None = None,
    requires_follow_up: bool = False,
    follow_up_summary: str | None = None,
    actor: str,
    actor_role: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role, request_id=request_id)
    if case.status == "CLOSED":
        raise ValidationFailedError("Cannot record a decision on a CLOSED case. Reopen the case first.", error_code="case_is_closed")

    dec_val = decision.strip().upper()
    if dec_val == "CONFIRMED_FRAUD":
        raise ValidationFailedError(
            "CONFIRMED_FRAUD is not permitted as a decision value here. Use SUSPICIOUS_ACTIVITY_IDENTIFIED or CONFIRMED_POLICY_VIOLATION.",
            error_code="invalid_decision_value",
        )
    if dec_val not in ALLOWED_DECISIONS:
        raise ValidationFailedError(f"Invalid decision '{decision}'. Allowed: {', '.join(ALLOWED_DECISIONS)}", error_code="invalid_decision_value")

    clean_findings = _require_text(findings, "findings")
    clean_rationale = _require_text(rationale, "rationale")
    refs = [r.strip() for r in (supporting_evidence_references or []) if r and r.strip()]
    clean_no_ev = (no_evidence_reason or "").strip() or None

    if not refs and not clean_no_ev:
        raise ValidationFailedError(
            "Decision requires at least one supporting_evidence_reference OR an explicit no_evidence_reason.",
            error_code="supporting_evidence_required",
        )
    if refs:
        existing_refs = set(
            db.execute(select(InvestigationEvidence.evidence_reference).where(InvestigationEvidence.case_id == case.id)).scalars().all()
        )
        missing = [r for r in refs if r not in existing_refs]
        if missing:
            raise ValidationFailedError(
                f"Supporting evidence reference(s) not found on case '{case.case_reference}': {missing}",
                error_code="invalid_supporting_evidence",
            )

    clean_fu = (follow_up_summary or "").strip() or None
    if requires_follow_up and not clean_fu:
        raise ValidationFailedError("follow_up_summary is required when requires_follow_up=true.", error_code="follow_up_summary_required")

    now_iso = _fmt_utc(_utc_now_dt())
    try:
        dec = InvestigationDecision(
            case_id=case.id,
            decision=dec_val,
            findings=clean_findings,
            rationale=clean_rationale,
            decided_by=actor,
            decided_at=now_iso,
            supporting_evidence_references_json=json.dumps(refs),
            no_evidence_reason=clean_no_ev,
            requires_follow_up=bool(requires_follow_up),
            follow_up_summary=clean_fu,
        )
        db.add(dec)
        case.last_activity_at = now_iso
        case.updated_at = now_iso
        db.flush()
        record_audit(
            db,
            action="CASE_DECISION_RECORDED",
            actor=actor,
            actor_role=actor_role,
            entity_type="investigation_case_decision",
            entity_id=f"{case.case_reference}:dec-{dec.id}",
            details={"case_reference": case.case_reference, "decision": dec_val, "evidence_count": len(refs), "requires_follow_up": bool(requires_follow_up)},
            request_id=request_id,
        )
        db.commit()
        db.refresh(dec)
    except Exception:
        db.rollback()
        raise
    return {
        "id": dec.id,
        "case_id": dec.case_id,
        "decision": dec.decision,
        "findings": dec.findings,
        "rationale": dec.rationale,
        "decided_by": dec.decided_by,
        "decided_at": dec.decided_at,
        "supporting_evidence_references": refs,
        "no_evidence_reason": dec.no_evidence_reason,
        "requires_follow_up": dec.requires_follow_up,
        "follow_up_summary": dec.follow_up_summary,
        "decision_origin": "HUMAN_ANALYST",
    }


def list_decisions(db: Session, case_id: int, *, actor: str, actor_role: str) -> list[dict[str, Any]]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role)
    rows = db.execute(select(InvestigationDecision).where(InvestigationDecision.case_id == case.id).order_by(InvestigationDecision.decided_at.asc(), InvestigationDecision.id.asc())).scalars().all()
    return [
        {
            "id": d.id,
            "case_id": d.case_id,
            "decision": d.decision,
            "findings": d.findings,
            "rationale": d.rationale,
            "decided_by": d.decided_by,
            "decided_at": d.decided_at,
            "supporting_evidence_references": json.loads(d.supporting_evidence_references_json) if d.supporting_evidence_references_json else [],
            "no_evidence_reason": d.no_evidence_reason,
            "requires_follow_up": d.requires_follow_up,
            "follow_up_summary": d.follow_up_summary,
            "decision_origin": "HUMAN_ANALYST",
        }
        for d in rows
    ]


# ---------------------------------------------------------------------------
# Chronological Timeline
# ---------------------------------------------------------------------------
def get_case_timeline(
    db: Session,
    case_id: int,
    *,
    event_type: str | None = None,
    offset: int = 0,
    limit: int = 50,
    actor: str,
    actor_role: str,
) -> dict[str, Any]:
    case = _get_case_or_404(db, case_id)
    _ensure_case_access(db, case, actor=actor, actor_role=actor_role)
    can_sens = _can_view_sensitive(case, actor, actor_role)

    events: list[dict[str, Any]] = []
    for sh in db.execute(select(InvestigationStatusHistory).where(InvestigationStatusHistory.case_id == case.id)).scalars().all():
        et = "CASE_CREATED" if sh.previous_status is None else ("ESCALATION" if sh.new_status == "ESCALATED" else ("RESOLUTION" if sh.new_status == "RESOLVED" else ("CLOSURE" if sh.new_status == "CLOSED" else ("REOPEN" if sh.previous_status in ("RESOLVED", "CLOSED") else "STATUS_CHANGE"))))
        events.append({
            "timestamp": sh.changed_at,
            "event_type": et,
            "actor": sh.changed_by,
            "summary": f"{sh.previous_status or 'NEW'} -> {sh.new_status}: {sh.reason}",
            "detail": sh.note or "",
        })
    for ah in db.execute(select(InvestigationAssignmentHistory).where(InvestigationAssignmentHistory.case_id == case.id)).scalars().all():
        events.append({
            "timestamp": ah.assigned_at,
            "event_type": "ASSIGNMENT",
            "actor": ah.assigned_by,
            "summary": f"Assigned: {ah.previous_assignee or 'UNASSIGNED'} -> {ah.new_assignee or 'UNASSIGNED'}",
            "detail": ah.reason,
        })
    for n in db.execute(select(InvestigationNote).where(InvestigationNote.case_id == case.id)).scalars().all():
        body = "[RESTRICTED — Sensitive note]" if (n.is_sensitive and not can_sens) else n.original_content
        events.append({
            "timestamp": n.created_at,
            "event_type": "NOTE",
            "actor": n.author_id,
            "summary": f"Note added ({n.note_type})",
            "detail": body[:240],
        })
    for rev in db.execute(select(InvestigationNoteRevision).where(InvestigationNoteRevision.case_id == case.id)).scalars().all():
        events.append({
            "timestamp": rev.corrected_at,
            "event_type": "NOTE_CORRECTION",
            "actor": rev.corrected_by,
            "summary": f"Note #{rev.note_id} corrected (rev {rev.revision_number})",
            "detail": rev.correction_reason,
        })
    for ev in db.execute(select(InvestigationEvidence).where(InvestigationEvidence.case_id == case.id)).scalars().all():
        events.append({
            "timestamp": ev.recorded_at,
            "event_type": "EVIDENCE",
            "actor": ev.recorded_by,
            "summary": f"Evidence {ev.evidence_reference} ({ev.evidence_type})",
            "detail": "[RESTRICTED]" if (ev.is_sensitive and not can_sens) else ev.title,
        })
    for d in db.execute(select(InvestigationDecision).where(InvestigationDecision.case_id == case.id)).scalars().all():
        events.append({
            "timestamp": d.decided_at,
            "event_type": "DECISION",
            "actor": d.decided_by,
            "summary": f"Human decision: {d.decision}",
            "detail": d.rationale[:240],
        })

    if event_type:
        want = event_type.strip().upper()
        events = [e for e in events if e["event_type"] == want]
    events.sort(key=lambda e: (e["timestamp"], e["event_type"], e["summary"]))
    return {"case_id": case.id, "case_reference": case.case_reference, "total": len(events), "offset": offset, "limit": limit, "items": events[offset : offset + limit]}


# ---------------------------------------------------------------------------
# Listing, Queues, Dashboard, SLA & Workload (zero N+1)
# ---------------------------------------------------------------------------
def list_cases(
    db: Session,
    *,
    status: str | None = None,
    priority: str | None = None,
    assigned_to: str | None = None,
    customer_id: str | None = None,
    overdue_only: bool = False,
    unassigned_only: bool = False,
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
    sort_by: str = "priority_due",
    offset: int = 0,
    limit: int = 50,
    actor: str,
    actor_role: str,
) -> dict[str, Any]:
    stmt = select(InvestigationCase)
    if actor_role != UserRole.ADMIN.value:
        stmt = stmt.where(
            or_(
                InvestigationCase.assigned_to.is_(None),
                InvestigationCase.assigned_to == actor,
                InvestigationCase.created_by == actor,
            )
        )
    if status:
        stmt = stmt.where(InvestigationCase.status.in_([s.strip().upper() for s in status.split(",") if s.strip()]))
    if priority:
        stmt = stmt.where(InvestigationCase.priority.in_([p.strip().upper() for p in priority.split(",") if p.strip()]))
    if unassigned_only:
        stmt = stmt.where(InvestigationCase.assigned_to.is_(None))
    elif assigned_to:
        stmt = stmt.where(InvestigationCase.assigned_to == assigned_to.strip().lower())
    if customer_id:
        stmt = stmt.where(InvestigationCase.customer_id == customer_id.strip())
    if date_from:
        stmt = stmt.where(InvestigationCase.created_at >= _normalize_ts_or_422(date_from, "date_from"))
    if date_to:
        stmt = stmt.where(InvestigationCase.created_at <= _normalize_ts_or_422(date_to, "date_to"))
    if search:
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                InvestigationCase.case_reference.ilike(pat),
                InvestigationCase.customer_id.ilike(pat),
                InvestigationCase.title.ilike(pat),
            )
        )

    now = _utc_now_dt()
    if overdue_only:
        now_iso = _fmt_utc(now)
        stmt = stmt.where(InvestigationCase.status.notin_(["RESOLVED", "CLOSED"]), InvestigationCase.due_at < now_iso)

    rows = db.execute(stmt).scalars().all()
    if sort_by == "latest_activity":
        rows.sort(key=lambda c: (c.last_activity_at, c.id), reverse=True)
    elif sort_by == "created_desc":
        rows.sort(key=lambda c: (c.created_at, c.id), reverse=True)
    elif sort_by == "due_asc":
        rows.sort(key=lambda c: (c.due_at, c.id))
    else:
        rows.sort(key=lambda c: (1 if c.status == "CLOSED" else 0, PRIORITY_ORDER.get(c.priority, 9), c.due_at, c.id))

    total = len(rows)
    page = rows[offset : offset + limit]
    r_map, a_map, f_map = _batch_load_refs(db, page)
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [
            _serialize_case(c, risk_snap=r_map.get(c.risk_snapshot_id), anom_res=a_map.get(c.anomaly_result_id), feat_snap=f_map.get(c.feature_snapshot_id), now=now)
            for c in page
        ],
    }


def get_dashboard_summary(db: Session, *, actor: str, actor_role: str) -> dict[str, Any]:
    stmt = select(InvestigationCase)
    if actor_role != UserRole.ADMIN.value:
        stmt = stmt.where(
            or_(
                InvestigationCase.assigned_to.is_(None),
                InvestigationCase.assigned_to == actor,
                InvestigationCase.created_by == actor,
            )
        )
    cases = db.execute(stmt).scalars().all()
    now = _utc_now_dt()
    status_dist = {s: 0 for s in CASE_STATUSES}
    prio_dist = {p: 0 for p in CASE_PRIORITIES}
    sla_dist = {"ON_TRACK": 0, "AT_RISK": 0, "OVERDUE": 0, "MET": 0, "CLOSED_LATE": 0}
    overdue = 0
    unassigned = 0
    crit_high_open = 0

    for c in cases:
        status_dist[c.status] = status_dist.get(c.status, 0) + 1
        prio_dist[c.priority] = prio_dist.get(c.priority, 0) + 1
        sla = _compute_sla(c, now=now)
        sla_dist[sla["sla_status"]] = sla_dist.get(sla["sla_status"], 0) + 1
        if c.status not in ("RESOLVED", "CLOSED"):
            if sla["is_overdue"]:
                overdue += 1
            if c.assigned_to is None:
                unassigned += 1
            if c.priority in ("CRITICAL", "HIGH"):
                crit_high_open += 1

    recent = sorted(cases, key=lambda c: (c.last_activity_at, c.id), reverse=True)[:10]
    r_map, a_map, f_map = _batch_load_refs(db, recent)
    return {
        "total_cases": len(cases),
        "open_cases": status_dist["OPEN"],
        "in_progress_cases": status_dist["IN_PROGRESS"],
        "pending_information_cases": status_dist["PENDING_INFORMATION"],
        "escalated_cases": status_dist["ESCALATED"],
        "pending_review_cases": status_dist["PENDING_REVIEW"],
        "resolved_cases": status_dist["RESOLVED"],
        "closed_cases": status_dist["CLOSED"],
        "critical_high_active_cases": crit_high_open,
        "overdue_cases": overdue,
        "unassigned_active_cases": unassigned,
        "status_distribution": status_dist,
        "priority_distribution": prio_dist,
        "sla_distribution": sla_dist,
        "sla_targets_hours": SLA_HOURS_BY_PRIORITY,
        "recently_updated": [
            _serialize_case(c, risk_snap=r_map.get(c.risk_snapshot_id), anom_res=a_map.get(c.anomaly_result_id), feat_snap=f_map.get(c.feature_snapshot_id), now=now)
            for c in recent
        ],
    }


def get_workload_summary(db: Session, *, actor: str, actor_role: str) -> dict[str, Any]:
    users = db.execute(select(User).order_by(User.username.asc())).scalars().all()
    cases = db.execute(select(InvestigationCase).where(InvestigationCase.status.notin_(["CLOSED"]))).scalars().all()
    by_user: dict[str, dict[str, Any]] = {
        u.username: {"username": u.username, "display_name": u.display_name, "role": u.role, "is_active": u.is_active, "total_active": 0, "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "overdue": 0}
        for u in users
    }
    now = _utc_now_dt()
    unassigned_bucket = {"total_active": 0, "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "overdue": 0}
    for c in cases:
        sla = _compute_sla(c, now=now)
        bucket = unassigned_bucket if c.assigned_to is None else by_user.get(c.assigned_to)
        if bucket is None:
            continue
        bucket["total_active"] += 1
        bucket[c.priority] = bucket.get(c.priority, 0) + 1
        if sla["is_overdue"]:
            bucket["overdue"] += 1
    items = list(by_user.values()) if actor_role == UserRole.ADMIN.value else [v for k, v in by_user.items() if k == actor]
    return {"assignees": items, "unassigned": unassigned_bucket}


def get_sla_summary(db: Session, *, actor: str, actor_role: str) -> dict[str, Any]:
    dash = get_dashboard_summary(db, actor=actor, actor_role=actor_role)
    return {
        "sla_basis": "elapsed_calendar_hours_utc",
        "targets_hours": SLA_HOURS_BY_PRIORITY,
        "overdue_active": dash["overdue_cases"],
        "distribution": dash["sla_distribution"],
        "total_cases": dash["total_cases"],
    }


def list_active_users(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(User).where(User.is_active.is_(True)).order_by(User.username.asc())).scalars().all()
    return [{"username": u.username, "display_name": u.display_name, "role": u.role} for u in rows]
