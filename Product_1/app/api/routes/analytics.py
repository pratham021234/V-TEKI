"""Executive analytics, SLA, activity feed, methodology, and audit log endpoints."""

from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_admin, require_any_user
from app.database.connection import get_db
from app.models.audit import AuditLog
from app.models.reviewed_outcome import ReviewedOutcome
from app.schemas.analytics import (
    ActivityFeedResponse,
    InvestigationAnalyticsResponse,
    RiskDistributionResponse,
    RiskReasonsResponse,
    SlaAnalyticsResponse,
)
from app.services.analytics_service import (
    get_activity_feed,
    get_executive_overview,
    get_investigation_analytics,
    get_live_methodology_payload,
    get_risk_distribution_analytics,
    get_risk_reasons_analytics,
    get_sla_analytics,
)

router = APIRouter(tags=["Analytics & Audit"])


@router.get("/analytics/overview")
def analytics_overview(
    as_of: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_executive_overview(db, as_of=as_of, actor=current_user.username, actor_role=current_user.role)


@router.get("/analytics/risk-distribution", response_model=RiskDistributionResponse)
def analytics_risk_distribution(
    as_of: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    assessment_status: Optional[str] = Query(default=None),
    reason_code: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_risk_distribution_analytics(
        db,
        as_of=as_of,
        category=category,
        assessment_status=assessment_status,
        reason_code=reason_code,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/analytics/risk-reasons", response_model=RiskReasonsResponse)
def analytics_risk_reasons(
    as_of: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    assessment_status: Optional[str] = Query(default=None),
    reason_code: Optional[str] = Query(default=None),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_risk_reasons_analytics(
        db,
        as_of=as_of,
        category=category,
        assessment_status=assessment_status,
        reason_code=reason_code,
    )


@router.get("/analytics/investigations", response_model=InvestigationAnalyticsResponse)
def analytics_investigations(
    status: Optional[str] = Query(default=None),
    assigned_to: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_investigation_analytics(
        db,
        status=status,
        assigned_to=assigned_to,
        date_from=date_from,
        date_to=date_to,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/analytics/sla", response_model=SlaAnalyticsResponse)
def analytics_sla(
    status: Optional[str] = Query(default=None),
    assigned_to: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_sla_analytics(
        db,
        status=status,
        assigned_to=assigned_to,
        date_from=date_from,
        date_to=date_to,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/analytics/activity", response_model=ActivityFeedResponse)
def analytics_activity(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_activity_feed(db, limit=limit, actor=current_user.username, actor_role=current_user.role)


@router.get("/analytics/methodology")
def analytics_methodology(
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Public live methodology enriched with persisted Isolation Forest metadata."""
    return get_live_methodology_payload(db)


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
