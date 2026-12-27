"""Isolation Forest anomaly detection, model registry, ranking, and comparison endpoints."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_admin, require_any_user
from app.database.connection import get_db
from app.schemas.anomaly import AnomalyBatchScoreRequest, AnomalyScoreRequest, AnomalyTrainRequest
from app.services.anomaly_service import (
    compare_persisted_models,
    get_anomaly_explanation,
    get_anomaly_history,
    get_anomaly_queue,
    list_anomaly_models,
    score_batch_anomaly,
    score_customer_anomaly,
    train_anomaly_model,
)

router = APIRouter(prefix="/anomaly", tags=["Anomaly Detection & Comparison"])


@router.post("/train")
def train_model(
    payload: AnomalyTrainRequest,
    current_user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Train and persist a reproducible Isolation Forest model (Admin role required)."""
    return train_anomaly_model(
        db,
        training_cutoff=payload.training_cutoff,
        feature_version=payload.feature_version,
        contamination=payload.contamination,
        n_estimators=payload.n_estimators,
        random_state=payload.random_state,
        force_new_version=payload.force_new_version,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/models")
def get_models(
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = list_anomaly_models(db)
    return {"total": len(items), "items": items}


@router.post("/score")
def score_one(
    payload: AnomalyScoreRequest,
    current_user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return score_customer_anomaly(
        db,
        customer_id=payload.customer_id,
        as_of=payload.as_of,
        model_version=payload.model_version,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.post("/score/batch")
def score_batch_endpoint(
    payload: AnomalyBatchScoreRequest,
    current_user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return score_batch_anomaly(
        db,
        as_of=payload.as_of,
        model_version=payload.model_version,
        customer_ids=payload.customer_ids,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/queue")
def anomaly_queue(
    as_of: Optional[str] = Query(default=None),
    model_version: Optional[str] = Query(default=None),
    anomaly_flag: Optional[bool] = Query(default=None),
    min_score: float = Query(default=0.0, ge=0.0, le=100.0),
    search: Optional[str] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=300),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_anomaly_queue(
        db,
        as_of=as_of,
        model_version=model_version,
        anomaly_flag=anomaly_flag,
        min_score=min_score,
        search=search,
        offset=offset,
        limit=limit,
    )


@router.get("/comparison")
def anomaly_comparison(
    as_of: str = Query(..., description="UTC cutoff timestamp."),
    model_version: Optional[str] = Query(default=None),
    rule_method_version: Optional[str] = Query(default=None),
    top_k: int = Query(default=20, ge=5, le=100),
    include_retrospective: bool = Query(default=False),
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compare_persisted_models(
        db,
        as_of=as_of,
        model_version=model_version,
        rule_method_version=rule_method_version,
        top_k=top_k,
        include_retrospective=include_retrospective,
        actor=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/{customer_id}/explanation")
def anomaly_explanation(
    customer_id: str,
    as_of: Optional[str] = Query(default=None),
    model_version: Optional[str] = Query(default=None),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_anomaly_explanation(db, customer_id, as_of=as_of, model_version=model_version)


@router.get("/{customer_id}/history")
def anomaly_history(
    customer_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    total, items = get_anomaly_history(db, customer_id, offset=offset, limit=limit)
    return {"customer_id": customer_id, "total": total, "offset": offset, "limit": limit, "items": items}
