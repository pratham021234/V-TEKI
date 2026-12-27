"""Customer profiles, point-in-time activity timeline, and device analysis endpoints."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_any_user
from app.core.exceptions import NotFoundError
from app.database.connection import get_db
from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import RiskSnapshot
from app.models.transaction import Transaction
from app.services.normalization_service import normalize_timestamp_utc

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.get("")
def list_customers(
    search: Optional[str] = Query(default=None),
    legacy_blocked: Optional[bool] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=300),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(Customer)
    count_stmt = select(func.count()).select_from(Customer)
    if search:
        term = f"%{search.strip()}%"
        cond = or_(Customer.customer_id.ilike(term), Customer.full_name.ilike(term), Customer.email.ilike(term))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    if legacy_blocked is not None:
        stmt = stmt.where(Customer.legacy_blocked == legacy_blocked)
        count_stmt = count_stmt.where(Customer.legacy_blocked == legacy_blocked)

    total = db.scalar(count_stmt) or 0
    rows = db.execute(
        stmt.order_by(Customer.customer_id.asc()).offset(offset).limit(limit)
    ).scalars().all()
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [
            {
                "customer_id": c.customer_id,
                "full_name": c.full_name,
                "email": c.email,
                "phone": c.phone,
                "account_created_at": c.account_created_at,
                "account_status": c.account_status,
                "legacy_blocked": c.legacy_blocked,
                "legacy_blocked_note": (
                    "Unverified historical operational decision — NOT confirmed fraud and contributes 0 risk points."
                ),
                "country": c.country,
            }
            for c in rows
        ],
    }


@router.get("/{customer_id}")
def get_customer_detail(
    customer_id: str,
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    c = db.get(Customer, customer_id)
    if c is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    dev_count = db.scalar(select(func.count()).select_from(Device).where(Device.customer_id == customer_id)) or 0
    login_count = db.scalar(select(func.count()).select_from(LoginEvent).where(LoginEvent.customer_id == customer_id)) or 0
    tx_count = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.customer_id == customer_id)) or 0
    latest_risk = db.execute(
        select(RiskSnapshot)
        .where(RiskSnapshot.customer_id == customer_id)
        .order_by(RiskSnapshot.as_of.desc())
        .limit(1)
    ).scalar_one_or_none()
    reviews = db.execute(
        select(ReviewedOutcome).where(ReviewedOutcome.customer_id == customer_id)
    ).scalars().all()

    return {
        "customer_id": c.customer_id,
        "full_name": c.full_name,
        "email": c.email,
        "phone": c.phone,
        "account_created_at": c.account_created_at,
        "account_status": c.account_status,
        "legacy_blocked": c.legacy_blocked,
        "legacy_blocked_note": (
            "Unverified historical operational flag — NOT ground-truth fraud and contributes 0 risk points."
        ),
        "country": c.country,
        "created_at": c.created_at,
        "summary_counts": {
            "devices": dev_count,
            "login_events": login_count,
            "transactions": tx_count,
        },
        "latest_risk": (
            {
                "snapshot_id": latest_risk.id,
                "score": latest_risk.score,
                "category": latest_risk.category,
                "as_of": latest_risk.as_of,
                "method_version": latest_risk.method_version,
                "observation_status": latest_risk.observation_status,
            }
            if latest_risk
            else None
        ),
        "post_period_reviewed_outcomes": [
            {
                "review_id": r.review_id,
                "outcome": r.outcome,
                "reviewed_at": r.reviewed_at,
                "reviewer_id": r.reviewer_id,
                "review_notes": r.review_notes,
                "warning": "Post-period retrospective label only; never used in historical risk scoring.",
            }
            for r in reviews
        ],
    }


@router.get("/{customer_id}/activity")
def get_customer_activity(
    customer_id: str,
    as_of: Optional[str] = Query(default=None, description="Optional cutoff to exclude events >= as_of."),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    c = db.get(Customer, customer_id)
    if c is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    cutoff_utc = normalize_timestamp_utc(as_of) if as_of else None

    l_stmt = select(LoginEvent).where(LoginEvent.customer_id == customer_id)
    t_stmt = select(Transaction).where(Transaction.customer_id == customer_id)
    if cutoff_utc:
        l_stmt = l_stmt.where(LoginEvent.event_timestamp < cutoff_utc)
        t_stmt = t_stmt.where(Transaction.transaction_timestamp < cutoff_utc)

    logins = db.execute(l_stmt.order_by(LoginEvent.event_timestamp.desc())).scalars().all()
    txns = db.execute(t_stmt.order_by(Transaction.transaction_timestamp.desc())).scalars().all()

    timeline: list[dict[str, Any]] = []
    for ev in logins:
        timeline.append(
            {
                "event_id": ev.event_id,
                "kind": "login",
                "timestamp": ev.event_timestamp,
                "device_id": ev.device_id,
                "status": ev.login_status,
                "detail": f"{ev.event_type} ({ev.login_status}) from {ev.location} [{ev.ip_address}]",
                "amount": None,
                "currency": None,
                "merchant_id": None,
                "ip_address": ev.ip_address,
                "location": ev.location,
            }
        )
    for tx in txns:
        timeline.append(
            {
                "event_id": tx.transaction_id,
                "kind": "transaction",
                "timestamp": tx.transaction_timestamp,
                "device_id": tx.device_id,
                "status": tx.status,
                "detail": f"{tx.transaction_type} {tx.currency} {tx.amount:,.2f} at {tx.merchant_id} ({tx.status})",
                "transaction_type": tx.transaction_type,
                "amount": tx.amount,
                "currency": tx.currency,
                "merchant_id": tx.merchant_id,
                "ip_address": None,
                "location": None,
            }
        )

    timeline.sort(key=lambda x: x["timestamp"], reverse=True)
    return {
        "customer_id": customer_id,
        "as_of_filter": cutoff_utc,
        "login_count": len(logins),
        "transaction_count": len(txns),
        "timeline": timeline,
    }


@router.get("/{customer_id}/devices")
def get_customer_devices(
    customer_id: str,
    as_of: Optional[str] = Query(default=None),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    c = db.get(Customer, customer_id)
    if c is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    cutoff_utc = normalize_timestamp_utc(as_of) if as_of else None
    d_stmt = select(Device).where(Device.customer_id == customer_id)
    if cutoff_utc:
        d_stmt = d_stmt.where(Device.first_seen_at < cutoff_utc)
    devices = db.execute(d_stmt.order_by(Device.first_seen_at.asc())).scalars().all()

    enriched = []
    for d in devices:
        peer_stmt = select(Device).where(
            Device.device_fingerprint == d.device_fingerprint,
            Device.customer_id != customer_id,
        )
        if cutoff_utc:
            peer_stmt = peer_stmt.where(Device.first_seen_at < cutoff_utc)
        peers = db.execute(peer_stmt).scalars().all()
        shared_with = []
        for p in peers:
            p_snap = db.execute(
                select(RiskSnapshot)
                .where(RiskSnapshot.customer_id == p.customer_id)
                .order_by(RiskSnapshot.as_of.desc())
                .limit(1)
            ).scalar_one_or_none()
            shared_with.append(
                {
                    "customer_id": p.customer_id,
                    "device_id": p.device_id,
                    "first_seen_at": p.first_seen_at,
                    "latest_risk_score": p_snap.score if p_snap else None,
                    "latest_risk_category": p_snap.category if p_snap else None,
                }
            )
        enriched.append(
            {
                "device_id": d.device_id,
                "device_fingerprint": d.device_fingerprint,
                "device_type": d.device_type,
                "first_seen_at": d.first_seen_at,
                "last_seen_at": d.last_seen_at,
                "is_emulator": d.is_emulator,
                "shared_account_count": len({s["customer_id"] for s in shared_with}),
                "shared_accounts": shared_with,
                "interpretation": (
                    "Not shared with other accounts prior to cutoff."
                    if not shared_with
                    else "Shared fingerprint detected. Sharing alone is NOT fraud evidence (e.g., family devices)."
                ),
            }
        )

    return {
        "customer_id": customer_id,
        "as_of_filter": cutoff_utc,
        "device_count": len(enriched),
        "devices": enriched,
    }
