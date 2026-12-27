"""Risk scoring, ranked queue, explanation, model comparison, and methodology endpoints."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_admin, require_any_user
from app.config import get_settings
from app.database.connection import get_db
from app.models.customer import Customer
from app.models.investigation import Investigation
from app.models.login_event import LoginEvent
from app.models.risk_snapshot import RiskSnapshot
from app.models.transaction import Transaction
from app.schemas.domain import RiskBatchScoreRequest, RiskCompareRequest, RiskScoreRequest
from app.services.anomaly_service import compare_rules_and_anomaly
from app.services.normalization_service import normalize_timestamp_utc
from app.services.reason_registry import get_methodology_payload
from app.services.risk_engine import (
    get_customer_risk_detail,
    score_batch,
    score_customer,
    seed_default_history,
)

router = APIRouter(prefix="/risk", tags=["Risk Intelligence"])


@router.get("/methodology")
def get_methodology() -> dict[str, Any]:
    """Expose actual live scoring rules, feature definitions, versions, and limitations."""
    settings = get_settings()
    return get_methodology_payload(
        high_value_threshold=settings.high_value_tx_threshold,
        high_topup_24h_threshold=settings.high_topup_24h_threshold,
        min_samples=settings.anomaly_min_samples,
    )


@router.post("/score")
def score_single_customer(
    payload: RiskScoreRequest,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return score_customer(
        db,
        customer_id=payload.customer_id,
        as_of=payload.as_of,
        method_version=payload.method_version,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.post("/score/batch")
def score_population_batch(
    payload: RiskBatchScoreRequest,
    current_user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Batch-score customers as of a cutoff timestamp (Admin role required)."""
    if payload.include_default_history:
        history_summaries = seed_default_history(db, actor=current_user.username, actor_role=current_user.role)
        primary = score_batch(
            db,
            as_of=payload.as_of,
            method_version=payload.method_version,
            customer_ids=payload.customer_ids,
            actor=current_user.username,
            actor_role=current_user.role,
        )
        return {**primary, "history_batches": history_summaries}

    return score_batch(
        db,
        as_of=payload.as_of,
        method_version=payload.method_version,
        customer_ids=payload.customer_ids,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/queue")
def get_investigation_queue(
    as_of: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None, description="Comma-separated: low,medium,high,critical"),
    min_score: float = Query(default=0.0, ge=0.0, le=100.0),
    max_score: float = Query(default=100.0, ge=0.0, le=100.0),
    investigation_status: Optional[str] = Query(default=None, description="unassigned, open, under_review, closed"),
    min_activity: int = Query(default=0, ge=0),
    sort_by: str = Query(default="score_desc", pattern="^(score_desc|latest_activity|oldest_unreviewed)$"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=300),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return prioritized, filterable, deterministically ordered customer investigation queue."""
    if as_of:
        target_as_of = normalize_timestamp_utc(as_of)
    else:
        target_as_of = db.execute(select(func.max(RiskSnapshot.as_of))).scalar_one_or_none()
        if target_as_of is None:
            return {"as_of": None, "total": 0, "offset": offset, "limit": limit, "items": []}

    snaps = db.execute(
        select(RiskSnapshot).where(RiskSnapshot.as_of == target_as_of)
    ).scalars().all()
    if not snaps:
        return {"as_of": target_as_of, "total": 0, "offset": offset, "limit": limit, "items": []}

    cust_map = {c.customer_id: c for c in db.execute(select(Customer)).scalars().all()}

    # Latest eligible activity (< target_as_of) and event count per customer
    l_stats = {
        cid: (max_ts, cnt)
        for cid, max_ts, cnt in db.execute(
            select(LoginEvent.customer_id, func.max(LoginEvent.event_timestamp), func.count())
            .where(LoginEvent.event_timestamp < target_as_of)
            .group_by(LoginEvent.customer_id)
        ).all()
    }
    t_stats = {
        cid: (max_ts, cnt)
        for cid, max_ts, cnt in db.execute(
            select(Transaction.customer_id, func.max(Transaction.transaction_timestamp), func.count())
            .where(Transaction.transaction_timestamp < target_as_of)
            .group_by(Transaction.customer_id)
        ).all()
    }

    # Latest investigation per customer
    invs = db.execute(select(Investigation).order_by(Investigation.updated_at.asc(), Investigation.id.asc())).scalars().all()
    latest_inv_map: dict[str, Investigation] = {}
    for inv in invs:
        latest_inv_map[inv.customer_id] = inv

    cat_filter = {c.strip().lower() for c in category.split(",") if c.strip()} if category else None

    rows: list[dict[str, Any]] = []
    for s in snaps:
        if cat_filter and s.category.lower() not in cat_filter:
            continue
        if s.score < min_score or s.score > max_score:
            continue

        l_max, l_cnt = l_stats.get(s.customer_id, (None, 0))
        t_max, t_cnt = t_stats.get(s.customer_id, (None, 0))
        act_cnt = int(l_cnt) + int(t_cnt)
        if act_cnt < min_activity:
            continue
        last_activity = max([ts for ts in [l_max, t_max] if ts is not None], default=None)

        inv = latest_inv_map.get(s.customer_id)
        inv_status = inv.status if inv else "unassigned"
        if investigation_status and inv_status != investigation_status:
            continue

        sorted_reasons = sorted(s.reasons, key=lambda r: (-r.points, r.reason_code))
        primary_reason = sorted_reasons[0].label if sorted_reasons else (
            "No activity observed" if s.observation_status == "no_activity" else "No risk rules triggered"
        )
        cust = cust_map.get(s.customer_id)

        rows.append(
            {
                "customer_id": s.customer_id,
                "full_name": cust.full_name if cust else s.customer_id,
                "legacy_blocked": cust.legacy_blocked if cust else False,
                "snapshot_id": s.id,
                "score": s.score,
                "category": s.category,
                "primary_reason": primary_reason,
                "reason_codes": [r.reason_code for r in sorted_reasons],
                "observation_status": s.observation_status,
                "activity_count": act_cnt,
                "last_activity": last_activity,
                "investigation_id": inv.id if inv else None,
                "investigation_status": inv_status,
                "investigation_outcome": inv.outcome if inv else None,
                "assigned_to": inv.assigned_to if inv else None,
                "method_version": s.method_version,
                "as_of": s.as_of,
            }
        )

    if sort_by == "score_desc":
        rows.sort(key=lambda r: (-r["score"], r["last_activity"] or "", r["customer_id"]))
    elif sort_by == "latest_activity":
        rows.sort(key=lambda r: (r["last_activity"] or "", -r["score"], r["customer_id"]), reverse=True)
    else:  # oldest_unreviewed
        rows.sort(
            key=lambda r: (
                0 if r["investigation_status"] in {"unassigned", "open"} else 1,
                r["last_activity"] or "9999",
                -r["score"],
                r["customer_id"],
            )
        )

    for rank, item in enumerate(rows, start=1):
        item["priority_rank"] = rank

    total = len(rows)
    return {
        "as_of": target_as_of,
        "sort_by": sort_by,
        "total": total,
        "offset": offset,
        "limit": limit,
        "available_as_of_cutoffs": sorted(
            db.execute(select(RiskSnapshot.as_of).distinct()).scalars().all()
        ),
        "items": rows[offset : offset + limit],
    }


@router.get("/customers/{customer_id}")
def get_customer_risk(
    customer_id: str,
    as_of: Optional[str] = Query(default=None),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_customer_risk_detail(db, customer_id, as_of=as_of)


@router.post("/compare")
def compare_models(
    payload: RiskCompareRequest,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compare_rules_and_anomaly(
        db,
        as_of=payload.as_of,
        top_k=payload.top_k,
        include_retrospective=payload.include_retrospective,
        actor=current_user.username,
        actor_role=current_user.role,
    )
