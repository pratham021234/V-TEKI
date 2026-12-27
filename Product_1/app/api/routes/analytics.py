"""Executive analytics overview, audit log viewer, and read-only reviewed outcomes endpoints."""

import json
from collections import Counter
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_admin, require_any_user
from app.database.connection import get_db
from app.models.audit import AuditLog
from app.models.customer import Customer
from app.models.device import Device
from app.models.ingestion import IngestionRun, QuarantineRecord
from app.models.investigation import Investigation
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import RiskSnapshot
from app.models.transaction import Transaction
from app.services.normalization_service import normalize_timestamp_utc

router = APIRouter(tags=["Analytics & Audit"])


@router.get("/analytics/overview")
def analytics_overview(
    as_of: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    total_customers = db.scalar(select(func.count()).select_from(Customer)) or 0
    total_devices = db.scalar(select(func.count()).select_from(Device)) or 0
    total_logins = db.scalar(select(func.count()).select_from(LoginEvent)) or 0
    total_txns = db.scalar(select(func.count()).select_from(Transaction)) or 0
    total_quarantine = db.scalar(select(func.count()).select_from(QuarantineRecord)) or 0
    total_runs = db.scalar(select(func.count()).select_from(IngestionRun)) or 0

    available_cutoffs = sorted(db.execute(select(RiskSnapshot.as_of).distinct()).scalars().all())
    if as_of:
        target_as_of = normalize_timestamp_utc(as_of)
    elif available_cutoffs:
        target_as_of = available_cutoffs[-1]
    else:
        target_as_of = None

    cat_counts = {"low": 0, "medium": 0, "high": 0, "critical": 0}
    obs_counts: dict[str, int] = {}
    customers_assessed = 0
    latest_scored_at = None
    reason_counter: Counter[str] = Counter()

    if target_as_of:
        raw_snaps = db.execute(
            select(RiskSnapshot)
            .where(RiskSnapshot.as_of == target_as_of)
            .order_by(RiskSnapshot.id.asc())
        ).scalars().all()
        # Deduplicate revisions so forced recomputes never double-count a customer
        latest_by_cust: dict[str, RiskSnapshot] = {}
        for rs in raw_snaps:
            latest_by_cust[rs.customer_id] = rs
        snaps = list(latest_by_cust.values())
        customers_assessed = len(snaps)
        for s in snaps:
            cat_counts[s.category] = cat_counts.get(s.category, 0) + 1
            obs_counts[s.observation_status] = obs_counts.get(s.observation_status, 0) + 1
            if latest_scored_at is None or s.computed_at > latest_scored_at:
                latest_scored_at = s.computed_at
            for r in s.reasons:
                reason_counter[r.reason_code] += 1

    inv_status_counts: dict[str, int] = {}
    for st, cnt in db.execute(select(Investigation.status, func.count()).group_by(Investigation.status)).all():
        inv_status_counts[st] = int(cnt)
    open_investigations = inv_status_counts.get("open", 0) + inv_status_counts.get("under_review", 0)

    # Daily event activity (transactions + logins)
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
    daily_activity = [
        {"date": d, "logins": login_daily.get(d, 0), "transactions": tx_daily.get(d, 0)}
        for d in all_days
    ]

    latest_run = db.execute(
        select(IngestionRun).order_by(IngestionRun.started_at.desc(), IngestionRun.run_id.desc()).limit(1)
    ).scalar_one_or_none()

    # Recent audit events visible to admins (non-admins see summary only)
    recent_audit: list[dict[str, Any]] = []
    if current_user.role == "admin":
        a_rows = db.execute(
            select(AuditLog).order_by(AuditLog.id.desc()).limit(10)
        ).scalars().all()
        recent_audit = [
            {
                "id": a.id,
                "action": a.action,
                "actor": a.actor,
                "actor_role": a.actor_role,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "status": a.status,
                "created_at": a.created_at,
            }
            for a in a_rows
        ]

    # Daily score progression across precomputed cutoffs
    risk_trend = []
    for cutoff in available_cutoffs:
        c_rows = db.execute(
            select(RiskSnapshot.category, func.count())
            .where(RiskSnapshot.as_of == cutoff)
            .group_by(RiskSnapshot.category)
        ).all()
        cm = {k: int(v) for k, v in c_rows}
        risk_trend.append(
            {
                "as_of": cutoff,
                "low": cm.get("low", 0),
                "medium": cm.get("medium", 0),
                "high": cm.get("high", 0),
                "critical": cm.get("critical", 0),
            }
        )

    return {
        "as_of": target_as_of,
        "available_as_of_cutoffs": available_cutoffs,
        "data_ready": total_customers > 0,
        "scoring_ready": customers_assessed > 0,
        "kpis": {
            "total_customers": total_customers,
            "customers_assessed": customers_assessed,
            "high_priority": cat_counts.get("high", 0),
            "critical_priority": cat_counts.get("critical", 0),
            "open_investigations": open_investigations,
            "total_ingestion_runs": total_runs,
            "quarantined_records": total_quarantine,
            "total_devices": total_devices,
            "total_login_events": total_logins,
            "total_transactions": total_txns,
        },
        "risk_distribution": cat_counts,
        "observation_status_distribution": obs_counts,
        "top_reason_codes": [{"reason_code": k, "count": v} for k, v in reason_counter.most_common()],
        "investigation_status_counts": inv_status_counts,
        "daily_activity": daily_activity,
        "risk_trend": risk_trend,
        "latest_scored_at": latest_scored_at,
        "latest_ingestion_run": (
            {
                "run_id": latest_run.run_id,
                "status": latest_run.status,
                "started_at": latest_run.started_at,
                "completed_at": latest_run.completed_at,
                "summary": json.loads(latest_run.summary_json) if latest_run.summary_json else {},
            }
            if latest_run
            else None
        ),
        "recent_audit_events": recent_audit,
    }


@router.get("/audit-logs")
def list_audit_logs(
    action: Optional[str] = Query(default=None),
    actor: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve append-only system audit history (Admin role required)."""
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor:
        stmt = stmt.where(AuditLog.actor == actor)
    rows = db.execute(stmt.order_by(AuditLog.id.desc()).limit(limit)).scalars().all()
    return {
        "total": len(rows),
        "items": [
            {
                "id": a.id,
                "action": a.action,
                "actor": a.actor,
                "actor_role": a.actor_role,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "status": a.status,
                "details": json.loads(a.details_json) if a.details_json else {},
                "created_at": a.created_at,
            }
            for a in rows
        ],
    }


@router.get("/reviewed-outcomes")
def list_reviewed_outcomes(
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only retrospective synthetic review labels (strictly post-period)."""
    rows = db.execute(
        select(ReviewedOutcome).order_by(ReviewedOutcome.reviewed_at.asc(), ReviewedOutcome.review_id.asc())
    ).scalars().all()
    return {
        "warning": "Post-period retrospective labels only. Never used as features for historical scoring.",
        "total": len(rows),
        "items": [
            {
                "review_id": r.review_id,
                "customer_id": r.customer_id,
                "outcome": r.outcome,
                "reviewed_at": r.reviewed_at,
                "reviewer_id": r.reviewer_id,
                "review_notes": r.review_notes,
            }
            for r in rows
        ],
    }
