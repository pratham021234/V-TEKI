"""Prompt 08 Executive Intelligence Dashboard & Analytics service layer.

Single source of truth for dashboard KPIs, risk distribution, reason frequencies,
historical trends, investigation/decision analytics, SLA compliance, and methodology.
Reuses Prompt 04 feature registry, Prompt 05 reason registry, Prompt 06 model registry,
and Prompt 07 case_service SLA/RBAC logic with zero N+1 queries.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.constants import UserRole
from app.core.exceptions import ValidationFailedError
from app.models.anomaly import AnomalyModel
from app.models.audit import AuditLog
from app.models.case import (
    InvestigationCase,
    InvestigationDecision,
)
from app.models.customer import Customer
from app.models.device import Device
from app.models.ingestion import IngestionRun, QuarantineRecord
from app.models.investigation import Investigation
from app.models.login_event import LoginEvent
from app.models.risk_snapshot import RiskReason, RiskSnapshot
from app.models.transaction import Transaction
from app.services.anomaly_service import ISOLATION_FOREST_FEATURES, _serialize_model
from app.services.case_service import (
    CASE_PRIORITIES,
    CASE_STATUSES,
    SLA_HOURS_BY_PRIORITY,
    _compute_sla,
)
from app.services.feature_registry import get_feature_registry_payload
from app.services.normalization_service import normalize_timestamp_utc
from app.services.reason_registry import (
    REASON_CODES,
    derive_assessment_status,
    get_methodology_payload,
)

ANALYST_VISIBLE_ACTIVITY_ACTIONS = {
    "ingestion_completed",
    "batch_risk_scoring",
    "anomaly_model_trained",
    "anomaly_batch_scored",
    "CASE_CREATED",
    "CASE_ASSIGNED",
    "CASE_REASSIGNED",
    "CASE_UNASSIGNED",
    "CASE_STATUS_CHANGED",
    "CASE_ESCALATED",
    "CASE_DECISION_RECORDED",
    "CASE_RESOLVED",
    "CASE_CLOSED",
    "CASE_REOPENED",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _norm_ts_or_422(ts: str, field: str) -> str:
    try:
        return normalize_timestamp_utc(ts)
    except ValueError as exc:
        raise ValidationFailedError(f"Invalid {field} '{ts}': {exc}", error_code="invalid_timestamp") from exc


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        norm = normalize_timestamp_utc(ts)
        return datetime.strptime(norm, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _permitted_cases_stmt(actor: str, actor_role: str):
    stmt = select(InvestigationCase)
    if actor_role != UserRole.ADMIN.value:
        stmt = stmt.where(
            or_(
                InvestigationCase.assigned_to.is_(None),
                InvestigationCase.assigned_to == actor,
                InvestigationCase.created_by == actor,
            )
        )
    return stmt


def _latest_snapshots_for_cutoff(
    db: Session,
    target_as_of: str | None,
) -> tuple[str | None, list[RiskSnapshot], dict[int, list[RiskReason]]]:
    """Return deduplicated latest snapshot per customer for ONE consistent method_version at target_as_of (2 SELECTs max)."""
    if not target_as_of:
        return None, [], {}
    method_ver = db.execute(
        select(RiskSnapshot.method_version)
        .where(RiskSnapshot.as_of == target_as_of)
        .order_by(RiskSnapshot.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if not method_ver:
        return None, [], {}

    raw_snaps = db.execute(
        select(RiskSnapshot)
        .where(RiskSnapshot.as_of == target_as_of, RiskSnapshot.method_version == method_ver)
        .order_by(RiskSnapshot.id.asc())
    ).scalars().all()

    latest_by_cust: dict[str, RiskSnapshot] = {}
    for rs in raw_snaps:
        latest_by_cust[rs.customer_id] = rs
    snaps = list(latest_by_cust.values())

    reasons_by_snap: dict[int, list[RiskReason]] = {}
    if snaps:
        snap_ids = [s.id for s in snaps]
        for r in db.execute(select(RiskReason).where(RiskReason.risk_snapshot_id.in_(snap_ids))).scalars().all():
            reasons_by_snap.setdefault(r.risk_snapshot_id, []).append(r)
    return method_ver, snaps, reasons_by_snap


def _build_dedup_risk_trend(db: Session, cutoffs: list[str]) -> list[dict[str, Any]]:
    """Compute deduplicated risk-band trend across stored cutoffs (never double-counts revisions or versions)."""
    if not cutoffs:
        return []
    rows = db.execute(
        select(
            RiskSnapshot.id,
            RiskSnapshot.customer_id,
            RiskSnapshot.as_of,
            RiskSnapshot.method_version,
            RiskSnapshot.category,
            RiskSnapshot.observation_status,
        )
        .where(RiskSnapshot.as_of.in_(cutoffs))
        .order_by(RiskSnapshot.as_of.asc(), RiskSnapshot.id.asc())
    ).all()

    # Determine latest method_version per cutoff
    latest_ver_by_cutoff: dict[str, str] = {}
    for _rid, _cid, as_of, mver, _cat, _obs in rows:
        latest_ver_by_cutoff[as_of] = mver

    # Deduplicate latest snapshot per (as_of, customer_id) within that single method_version
    dedup: dict[tuple[str, str], tuple[str, str]] = {}
    for _rid, cid, as_of, mver, cat, obs in rows:
        if mver != latest_ver_by_cutoff.get(as_of):
            continue
        dedup[(as_of, cid)] = (cat, obs)

    trend = []
    for cutoff in cutoffs:
        cm = {"low": 0, "medium": 0, "high": 0, "critical": 0, "unassessed": 0}
        for (ao, _cid), (cat, obs) in dedup.items():
            if ao != cutoff:
                continue
            if derive_assessment_status(obs) == "unassessed":
                cm["unassessed"] += 1
            else:
                cm[cat] = cm.get(cat, 0) + 1
        trend.append(
            {
                "as_of": cutoff,
                "method_version": latest_ver_by_cutoff.get(cutoff),
                "low": cm["low"],
                "medium": cm["medium"],
                "high": cm["high"],
                "critical": cm["critical"],
                "unassessed": cm["unassessed"],
                "total": sum(cm.values()),
            }
        )
    return trend


def get_risk_distribution_analytics(
    db: Session,
    *,
    as_of: str | None = None,
    category: str | None = None,
    assessment_status: str | None = None,
    reason_code: str | None = None,
    actor: str = "system",
    actor_role: str = "admin",
) -> dict[str, Any]:
    total_customers = int(db.scalar(select(func.count()).select_from(Customer)) or 0)
    cutoffs = sorted(db.execute(select(RiskSnapshot.as_of).distinct()).scalars().all())
    target_as_of = _norm_ts_or_422(as_of, "as_of") if as_of else (cutoffs[-1] if cutoffs else None)

    method_ver, snaps, reasons_by_snap = _latest_snapshots_for_cutoff(db, target_as_of)

    cat_filter = {c.strip().lower() for c in category.split(",") if c.strip()} if category else None
    assess_filter = {a.strip().lower() for a in assessment_status.split(",") if a.strip()} if assessment_status else None
    rc_filter = reason_code.strip().upper() if reason_code else None

    if cat_filter and not cat_filter.issubset({"low", "medium", "high", "critical", "unassessed"}):
        raise ValidationFailedError(f"Invalid category filter: {sorted(cat_filter)}", error_code="invalid_filter")
    if assess_filter and not assess_filter.issubset({"assessed", "limited", "unassessed"}):
        raise ValidationFailedError(f"Invalid assessment_status filter: {sorted(assess_filter)}", error_code="invalid_filter")

    # Active case customers (deduplicated)
    active_case_cids = set(
        db.execute(
            select(InvestigationCase.customer_id)
            .where(InvestigationCase.status.notin_(["RESOLVED", "CLOSED"]))
            .distinct()
        ).scalars().all()
    )

    risk_bands = {"low": 0, "medium": 0, "high": 0, "critical": 0, "unassessed": 0}
    assess_dist = {"assessed": 0, "limited": 0, "unassessed": 0}
    hist_bins = [
        {"range": "0-19", "min": 0, "max": 19, "count": 0},
        {"range": "20-39", "min": 20, "max": 39, "count": 0},
        {"range": "40-59", "min": 40, "max": 59, "count": 0},
        {"range": "60-79", "min": 60, "max": 79, "count": 0},
        {"range": "80-100", "min": 80, "max": 100, "count": 0},
    ]

    snapped_cids = set()
    assessed_eligible = 0
    matched_cids: set[str] = set()

    for s in snaps:
        snapped_cids.add(s.customer_id)
        ast = derive_assessment_status(s.observation_status)
        s_reasons = {r.reason_code for r in reasons_by_snap.get(s.id, [])}
        effective_band = "unassessed" if ast == "unassessed" else s.category

        if cat_filter and effective_band not in cat_filter:
            continue
        if assess_filter and ast not in assess_filter:
            continue
        if rc_filter and rc_filter not in s_reasons:
            continue

        matched_cids.add(s.customer_id)
        assess_dist[ast] = assess_dist.get(ast, 0) + 1
        risk_bands[effective_band] = risk_bands.get(effective_band, 0) + 1
        if ast != "unassessed":
            assessed_eligible += 1
            for b in hist_bins:
                if b["min"] <= int(round(s.score)) <= b["max"]:
                    b["count"] += 1
                    break

    # Customers with NO snapshot at target_as_of are explicitly unassessed (never silently low!)
    unsnapped_count = max(0, total_customers - len(snapped_cids))
    include_unsnapped = (not rc_filter) and (not cat_filter or "unassessed" in cat_filter) and (not assess_filter or "unassessed" in assess_filter)
    if include_unsnapped:
        risk_bands["unassessed"] += unsnapped_count
        assess_dist["unassessed"] += unsnapped_count

    unassessed_total = risk_bands["unassessed"]
    trend = _build_dedup_risk_trend(db, cutoffs)
    trend_sufficient = len(trend) >= 2
    trend_note = (
        "Risk-assessment activity across stored UTC cutoffs (deduplicated per customer within latest method_version per cutoff). Score changes reflect observed activity, not confirmed fraud."
        if trend_sufficient
        else "Insufficient historical cutoffs (< 2) to display a meaningful assessment trend."
    )

    with_case = len(matched_cids & active_case_cids) if (cat_filter or assess_filter or rc_filter) else len(active_case_cids)
    total_represented = sum(risk_bands.values())

    return {
        "as_of": target_as_of,
        "available_as_of_cutoffs": cutoffs,
        "method_version": method_ver,
        "filters": {"as_of": target_as_of, "category": category, "assessment_status": assessment_status, "reason_code": rc_filter},
        "total_customers": total_customers,
        "customers_assessed": assessed_eligible,
        "unassessed_customers": unassessed_total,
        "customers_with_active_case": with_case,
        "customers_without_active_case": max(0, (total_represented if (cat_filter or assess_filter or rc_filter) else total_customers) - with_case),
        "risk_bands": risk_bands,
        "assessment_status_distribution": assess_dist,
        "score_histogram": hist_bins,
        "risk_trend": trend,
        "trend_sufficient": trend_sufficient,
        "trend_note": trend_note,
    }


def _compute_reason_items(
    snaps: list[RiskSnapshot],
    reasons_by_snap: dict[int, list[RiskReason]],
    *,
    cat_filter: set[str] | None = None,
    assess_filter: set[str] | None = None,
    rc_filter: str | None = None,
) -> tuple[int, list[dict[str, Any]]]:
    assessed_count = 0
    counts: Counter[str] = Counter()
    pts_sum: dict[str, float] = {}
    for s in snaps:
        ast = derive_assessment_status(s.observation_status)
        if cat_filter and (s.category if ast != "unassessed" else "unassessed") not in cat_filter:
            continue
        if assess_filter and ast not in assess_filter:
            continue
        s_reasons = reasons_by_snap.get(s.id, [])
        if rc_filter and not any(r.reason_code == rc_filter for r in s_reasons):
            continue
        if ast != "unassessed":
            assessed_count += 1
        seen_codes: set[str] = set()
        for r in s_reasons:
            if rc_filter and r.reason_code != rc_filter:
                continue
            if r.reason_code in seen_codes:
                continue
            seen_codes.add(r.reason_code)
            counts[r.reason_code] += 1
            pts_sum[r.reason_code] = pts_sum.get(r.reason_code, 0.0) + float(r.points)

    items = []
    for code, spec in sorted(REASON_CODES.items(), key=lambda kv: kv[1]["display_order"]):
        if rc_filter and code != rc_filter:
            continue
        c = int(counts.get(code, 0))
        pct = round(100.0 * c / assessed_count, 2) if assessed_count > 0 else 0.0
        items.append(
            {
                "rule_id": spec["rule_id"],
                "reason_code": code,
                "label": spec["label"],
                "points_per_trigger": spec["points"],
                "trigger_definition": spec["trigger_definition"],
                "affected_customers": c,
                "pct_of_assessed": pct,
                "total_contribution_points": round(pts_sum.get(code, 0.0), 2),
            }
        )
    return assessed_count, items


def get_risk_reasons_analytics(
    db: Session,
    *,
    as_of: str | None = None,
    category: str | None = None,
    assessment_status: str | None = None,
    reason_code: str | None = None,
) -> dict[str, Any]:
    cutoffs = sorted(db.execute(select(RiskSnapshot.as_of).distinct()).scalars().all())
    target_as_of = _norm_ts_or_422(as_of, "as_of") if as_of else (cutoffs[-1] if cutoffs else None)
    method_ver, snaps, reasons_by_snap = _latest_snapshots_for_cutoff(db, target_as_of)

    cat_filter = {c.strip().lower() for c in category.split(",") if c.strip()} if category else None
    assess_filter = {a.strip().lower() for a in assessment_status.split(",") if a.strip()} if assessment_status else None
    rc_filter = reason_code.strip().upper() if reason_code else None
    assessed_count, items = _compute_reason_items(
        snaps, reasons_by_snap, cat_filter=cat_filter, assess_filter=assess_filter, rc_filter=rc_filter
    )
    return {
        "as_of": target_as_of,
        "method_version": method_ver,
        "filters": {"as_of": target_as_of, "category": category, "assessment_status": assessment_status, "reason_code": rc_filter},
        "assessed_customers": assessed_count,
        "items": items,
    }


def get_investigation_analytics(
    db: Session,
    *,
    status: str | None = None,
    assigned_to: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    actor: str,
    actor_role: str,
) -> dict[str, Any]:
    stmt = _permitted_cases_stmt(actor, actor_role)
    if status:
        stmt = stmt.where(InvestigationCase.status.in_([s.strip().upper() for s in status.split(",") if s.strip()]))
    if assigned_to:
        stmt = stmt.where(InvestigationCase.assigned_to == assigned_to.strip().lower())
    if date_from:
        stmt = stmt.where(InvestigationCase.created_at >= _norm_ts_or_422(date_from, "date_from"))
    if date_to:
        stmt = stmt.where(InvestigationCase.created_at <= _norm_ts_or_422(date_to, "date_to"))

    cases = db.execute(stmt).scalars().all()
    case_ids = [c.id for c in cases]
    now = _utc_now()

    status_dist = {s: 0 for s in CASE_STATUSES}
    prio_dist = {p: 0 for p in CASE_PRIORITIES}
    assignee_map: dict[str, dict[str, Any]] = {}
    unassigned_active = 0
    reopened = 0
    ages_hours: list[float] = []
    res_hours: list[float] = []
    created_daily: Counter[str] = Counter()
    resolved_daily: Counter[str] = Counter()
    cust_all: set[str] = set()
    cust_active: set[str] = set()

    for c in cases:
        cust_all.add(c.customer_id)
        status_dist[c.status] = status_dist.get(c.status, 0) + 1
        prio_dist[c.priority] = prio_dist.get(c.priority, 0) + 1
        if c.reopen_count > 0:
            reopened += 1
        if c.created_at:
            created_daily[c.created_at[:10]] += 1
        opened_dt = _parse_iso(c.opened_at)
        if opened_dt:
            ages_hours.append(max((now - opened_dt).total_seconds(), 0.0) / 3600.0)
        if c.resolved_at:
            resolved_daily[c.resolved_at[:10]] += 1
            res_dt = _parse_iso(c.resolved_at)
            if opened_dt and res_dt and res_dt >= opened_dt:
                res_hours.append((res_dt - opened_dt).total_seconds() / 3600.0)
        if c.status not in ("RESOLVED", "CLOSED"):
            cust_active.add(c.customer_id)
            if c.assigned_to is None:
                unassigned_active += 1
        if c.assigned_to:
            b = assignee_map.setdefault(
                c.assigned_to,
                {"assignee": c.assigned_to, "total": 0, "active": 0, "overdue": 0},
            )
            b["total"] += 1
            if c.status not in ("RESOLVED", "CLOSED"):
                b["active"] += 1
                if _compute_sla(c, now=now)["is_overdue"]:
                    b["overdue"] += 1

    # Append-only decisions (latest decision outcome preserved alongside full counts)
    dec_counts: dict[str, int] = {}
    follow_up_case_ids: set[int] = set()
    if case_ids:
        for d in db.execute(select(InvestigationDecision).where(InvestigationDecision.case_id.in_(case_ids))).scalars().all():
            dec_counts[d.decision] = dec_counts.get(d.decision, 0) + 1
            if d.requires_follow_up:
                follow_up_case_ids.add(d.case_id)

    return {
        "filters": {"status": status, "assigned_to": assigned_to, "date_from": date_from, "date_to": date_to},
        "total_cases": len(cases),
        "unique_customers_with_cases": len(cust_all),
        "unique_customers_with_active_cases": len(cust_active),
        "status_distribution": status_dist,
        "priority_distribution": prio_dist,
        "cases_by_assignee": sorted(assignee_map.values(), key=lambda r: (-r["active"], r["assignee"])),
        "unassigned_active_cases": unassigned_active,
        "decisions_by_outcome": dec_counts,
        "reopened_cases": reopened,
        "follow_up_required_cases": len(follow_up_case_ids),
        "avg_case_age_hours": round(sum(ages_hours) / len(ages_hours), 2) if ages_hours else None,
        "avg_resolution_hours": round(sum(res_hours) / len(res_hours), 2) if res_hours else None,
        "cases_created_over_time": [{"date": d, "count": int(v)} for d, v in sorted(created_daily.items())],
        "cases_resolved_over_time": [{"date": d, "count": int(v)} for d, v in sorted(resolved_daily.items())],
    }


def get_sla_analytics(
    db: Session,
    *,
    status: str | None = None,
    assigned_to: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    evaluated_at: datetime | None = None,
    actor: str,
    actor_role: str,
) -> dict[str, Any]:
    stmt = _permitted_cases_stmt(actor, actor_role)
    if status:
        stmt = stmt.where(InvestigationCase.status.in_([s.strip().upper() for s in status.split(",") if s.strip()]))
    if assigned_to:
        stmt = stmt.where(InvestigationCase.assigned_to == assigned_to.strip().lower())
    if date_from:
        stmt = stmt.where(InvestigationCase.created_at >= _norm_ts_or_422(date_from, "date_from"))
    if date_to:
        stmt = stmt.where(InvestigationCase.created_at <= _norm_ts_or_422(date_to, "date_to"))

    cases = db.execute(stmt).scalars().all()
    now = evaluated_at or _utc_now()
    dist = {"ON_TRACK": 0, "AT_RISK": 0, "OVERDUE": 0, "MET": 0, "CLOSED_LATE": 0}
    for c in cases:
        st = _compute_sla(c, now=now)["sla_status"]
        dist[st] = dist.get(st, 0) + 1

    active_total = dist["ON_TRACK"] + dist["AT_RISK"] + dist["OVERDUE"]
    completed_total = dist["MET"] + dist["CLOSED_LATE"]
    total_all = len(cases)
    non_breached = dist["ON_TRACK"] + dist["AT_RISK"] + dist["MET"]
    breached = dist["OVERDUE"] + dist["CLOSED_LATE"]

    completed_pct = round(100.0 * dist["MET"] / completed_total, 2) if completed_total > 0 else None
    overall_pct = round(100.0 * non_breached / total_all, 2) if total_all > 0 else None
    return {
        "sla_basis": "elapsed_calendar_hours_utc",
        "evaluated_at_utc": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "targets_hours": SLA_HOURS_BY_PRIORITY,
        "filters": {"status": status, "assigned_to": assigned_to, "date_from": date_from, "date_to": date_to},
        "total_cases": total_all,
        "active_cases_count": active_total,
        "completed_cases_count": completed_total,
        "within_sla": dist["ON_TRACK"],
        "at_risk": dist["AT_RISK"],
        "overdue": dist["OVERDUE"],
        "resolved_within_sla": dist["MET"],
        "resolved_after_sla": dist["CLOSED_LATE"],
        "non_breached_cases": non_breached,
        "breached_cases": breached,
        "sla_compliance_pct": completed_pct,
        "completed_sla_compliance_pct": completed_pct,
        "overall_sla_compliance_pct": overall_pct,
        "sla_compliance_scope": "completed_cases_only",
        "sla_compliance_explanation": (
            f"Completed SLA rate ({completed_pct if completed_pct is not None else 'N/A'}%) = MET ({dist['MET']}) / "
            f"(MET + CLOSED_LATE) ({completed_total}); excludes active overdue cases ({dist['OVERDUE']}). "
            f"Overall non-breached SLA rate ({overall_pct if overall_pct is not None else 'N/A'}%) = "
            f"(ON_TRACK + AT_RISK + MET) ({non_breached}) / total cases ({total_all}). "
            "SLA clock uses elapsed calendar hours UTC without pausing for PENDING_INFORMATION or reopens."
        ),
        "distribution": dist,
    }


def get_activity_feed(
    db: Session,
    *,
    limit: int = 20,
    actor: str,
    actor_role: str,
) -> dict[str, Any]:
    stmt = select(AuditLog)
    if actor_role != UserRole.ADMIN.value:
        # Analysts see non-sensitive operational events only (never authorization_denied/internal admin audits)
        stmt = stmt.where(
            AuditLog.action.in_(ANALYST_VISIBLE_ACTIVITY_ACTIONS),
            AuditLog.status == "success",
        )
    rows = db.execute(stmt.order_by(AuditLog.id.desc()).limit(limit)).scalars().all()
    items = [
        {
            "id": a.id,
            "timestamp": a.created_at,
            "actor": a.actor,
            "actor_role": a.actor_role,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "outcome": a.status,
        }
        for a in rows
    ]
    return {"scope": "admin_full" if actor_role == UserRole.ADMIN.value else "analyst_operational", "total": len(items), "items": items}


def get_live_methodology_payload(db: Session) -> dict[str, Any]:
    """Enrich live methodology payload with actual persisted Isolation Forest metadata & full 12-feature registry."""
    settings = get_settings()
    base = get_methodology_payload(
        settings.high_value_tx_threshold,
        settings.high_topup_24h_threshold,
        settings.anomaly_min_samples,
    )
    feat_reg = get_feature_registry_payload(settings.high_value_tx_threshold)
    base["features"] = feat_reg["features"]
    base["high_value_threshold_version"] = feat_reg["high_value_threshold_version"]
    base["temporal_rule"] = feat_reg["temporal_rule"]

    latest_model = db.execute(select(AnomalyModel).order_by(AnomalyModel.id.desc()).limit(1)).scalar_one_or_none()
    if latest_model is not None:
        ser = _serialize_model(latest_model)
        base["anomaly_model_version"] = ser["model_version"]
        base["anomaly_detection"] = {
            "algorithm": "scikit-learn IsolationForest",
            "model_version": ser["model_version"],
            "feature_set_version": ser["feature_set_version"],
            "preprocessing_version": ser["preprocessing_version"],
            "training_cutoff": ser["training_cutoff"],
            "training_population_size": ser["training_population_size"],
            "feature_count": len(ser["feature_names"]),
            "features_used": ser["feature_names"],
            "parameters": {
                "n_estimators": ser["n_estimators"],
                "contamination": ser["contamination"],
                "random_state": ser["random_state"],
            },
            "evaluation_mode": "in_sample_descriptive_ranking",
            "evaluation_disclosure": (
                "The persisted model was fitted and ranked on the same 288 active customers at the training cutoff. "
                "Metrics represent an in-sample descriptive ranking, NOT out-of-sample or independent validation."
            ),
            "unavailable_condition": f"Fewer than {settings.anomaly_min_samples} customers with prior activity (< as_of).",
            "interpretation": "Anomaly score = relative statistical unusualness under the fitted model (0-100). It is NOT a probability of fraud.",
        }
    else:
        base["anomaly_detection"]["features_used"] = ISOLATION_FOREST_FEATURES
        base["anomaly_detection"]["model_status"] = "not_trained_yet"
        base["anomaly_detection"]["evaluation_mode"] = "unavailable"
    return base


def get_executive_overview(
    db: Session,
    *,
    as_of: str | None = None,
    actor: str,
    actor_role: str,
) -> dict[str, Any]:
    """Unified, zero-N+1 Executive Overview preserving all prior keys plus Prompt 08 KPIs."""
    t0 = time.perf_counter()
    total_customers = int(db.scalar(select(func.count()).select_from(Customer)) or 0)
    total_devices = int(db.scalar(select(func.count()).select_from(Device)) or 0)
    total_logins = int(db.scalar(select(func.count()).select_from(LoginEvent)) or 0)
    total_txns = int(db.scalar(select(func.count()).select_from(Transaction)) or 0)
    total_quarantine = int(db.scalar(select(func.count()).select_from(QuarantineRecord)) or 0)
    total_runs = int(db.scalar(select(func.count()).select_from(IngestionRun)) or 0)

    rdist = get_risk_distribution_analytics(db, as_of=as_of, actor=actor, actor_role=actor_role)
    _mver, ov_snaps, ov_reasons = _latest_snapshots_for_cutoff(db, rdist["as_of"])
    _acnt, reason_items = _compute_reason_items(ov_snaps, ov_reasons)
    reasons_data = {"items": reason_items}
    inv_data = get_investigation_analytics(db, actor=actor, actor_role=actor_role)
    sla_data = get_sla_analytics(db, actor=actor, actor_role=actor_role)
    activity = get_activity_feed(db, limit=12, actor=actor, actor_role=actor_role)

    # Keep legacy investigation table counts exposed cleanly for backward compatibility
    legacy_inv_counts: dict[str, int] = {}
    for st, cnt in db.execute(select(Investigation.status, func.count()).group_by(Investigation.status)).all():
        legacy_inv_counts[st] = int(cnt)

    # Daily event volume
    tx_daily = {
        day: int(cnt)
        for day, cnt in db.execute(
            select(func.substr(Transaction.transaction_timestamp, 1, 10), func.count())
            .group_by(func.substr(Transaction.transaction_timestamp, 1, 10))
            .order_by(func.substr(Transaction.transaction_timestamp, 1, 10))
        ).all()
    }
    login_daily = {
        day: int(cnt)
        for day, cnt in db.execute(
            select(func.substr(LoginEvent.event_timestamp, 1, 10), func.count())
            .group_by(func.substr(LoginEvent.event_timestamp, 1, 10))
            .order_by(func.substr(LoginEvent.event_timestamp, 1, 10))
        ).all()
    }
    all_days = sorted(set(tx_daily) | set(login_daily))
    daily_activity = [{"date": d, "logins": login_daily.get(d, 0), "transactions": tx_daily.get(d, 0)} for d in all_days]

    latest_run = db.execute(
        select(IngestionRun).order_by(IngestionRun.started_at.desc(), IngestionRun.run_id.desc()).limit(1)
    ).scalar_one_or_none()
    lr_summary = json.loads(latest_run.summary_json) if (latest_run and latest_run.summary_json) else {}
    latest_scored_at = None
    if rdist["as_of"]:
        latest_scored_at = db.execute(
            select(func.max(RiskSnapshot.computed_at)).where(RiskSnapshot.as_of == rdist["as_of"])
        ).scalar_one_or_none()

    sd = inv_data["status_distribution"]
    active_case_total = sd["OPEN"] + sd["IN_PROGRESS"] + sd["PENDING_INFORMATION"] + sd["ESCALATED"] + sd["PENDING_REVIEW"]

    return {
        "as_of": rdist["as_of"],
        "available_as_of_cutoffs": rdist["available_as_of_cutoffs"],
        "data_ready": total_customers > 0,
        "scoring_ready": rdist["customers_assessed"] > 0,
        "kpis": {
            "total_customers": total_customers,
            "customers_assessed": rdist["customers_assessed"],
            "unassessed_customers": rdist["unassessed_customers"],
            "high_priority": rdist["risk_bands"]["high"],
            "critical_priority": rdist["risk_bands"]["critical"],
            "open_investigations": active_case_total,
            "overdue_cases": sla_data["overdue"],
            "pending_review_cases": sd["PENDING_REVIEW"],
            "total_ingestion_runs": total_runs,
            "quarantined_records": total_quarantine,
            "total_devices": total_devices,
            "total_login_events": total_logins,
            "total_transactions": total_txns,
        },
        "risk_distribution": rdist["risk_bands"],
        "observation_status_distribution": rdist["assessment_status_distribution"],
        "top_reason_codes": [
            {"reason_code": it["reason_code"], "rule_id": it["rule_id"], "label": it["label"], "count": it["affected_customers"], "pct_of_assessed": it["pct_of_assessed"]}
            for it in reasons_data["items"]
        ],
        "investigation_status_counts": sd,
        "legacy_investigation_status_counts": legacy_inv_counts,
        "workload_summary": {
            "cases_by_assignee": inv_data["cases_by_assignee"],
            "unassigned_active_cases": inv_data["unassigned_active_cases"],
            "overdue_cases": sla_data["overdue"],
            "at_risk_cases": sla_data["at_risk"],
            "avg_case_age_hours": inv_data["avg_case_age_hours"],
            "avg_resolution_hours": inv_data["avg_resolution_hours"],
        },
        "sla_summary": sla_data,
        "data_quality_summary": {
            "latest_run_id": latest_run.run_id if latest_run else None,
            "latest_status": latest_run.status if latest_run else None,
            "records_received": lr_summary.get("total_rows_processed", lr_summary.get("total_received", 0)),
            "records_inserted": lr_summary.get("total_inserted", 0),
            "records_normalized": lr_summary.get("total_normalized", 0),
            "duplicates_skipped": lr_summary.get("duplicates_skipped", 0),
            "run_quarantined": lr_summary.get("quarantined_records", 0),
            "current_quarantine_count": total_quarantine,
        },
        "daily_activity": daily_activity,
        "risk_trend": rdist["risk_trend"],
        "trend_sufficient": rdist["trend_sufficient"],
        "trend_note": rdist["trend_note"],
        "latest_scored_at": latest_scored_at,
        "latest_ingestion_run": (
            {
                "run_id": latest_run.run_id,
                "status": latest_run.status,
                "started_at": latest_run.started_at,
                "completed_at": latest_run.completed_at,
                "summary": lr_summary,
            }
            if latest_run
            else None
        ),
        "recent_audit_events": [
            {
                "id": it["id"],
                "action": it["action"],
                "actor": it["actor"],
                "actor_role": it["actor_role"],
                "entity_type": it["entity_type"],
                "entity_id": it["entity_id"],
                "status": it["outcome"],
                "created_at": it["timestamp"],
            }
            for it in activity["items"]
        ],
        "activity_scope": activity["scope"],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
