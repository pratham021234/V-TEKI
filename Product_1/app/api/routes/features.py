"""Point-in-time feature registry, generation, batch, and historical retrieval endpoints."""

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_admin, require_any_user
from app.config import get_settings
from app.core.exceptions import ForbiddenError, NotFoundError
from app.database.connection import get_db
from app.schemas.domain import FeatureBatchRequest, FeatureGenerateRequest
from app.services.feature_registry import get_feature_registry_payload
from app.services.feature_service import (
    generate_and_persist_features,
    generate_features_batch_with_metrics,
    get_feature_history,
    get_latest_feature_snapshot,
)

router = APIRouter(prefix="/features", tags=["Point-in-Time Features"])


@router.get("/registry")
def get_registry() -> dict[str, Any]:
    """Return central versioned feature definitions, temporal rules, and threshold metadata."""
    return get_feature_registry_payload(get_settings().high_value_tx_threshold)


@router.post("/generate")
def generate_features(
    payload: FeatureGenerateRequest,
    current_user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.customer_id:
        snap, data = generate_and_persist_features(
            db,
            customer_id=payload.customer_id,
            as_of=payload.as_of,
            feature_version=payload.feature_version,
            force_recompute=payload.force_recompute,
        )
        return {"snapshot_id": snap.id, **data}

    if current_user.role != "admin":
        raise ForbiddenError("Batch feature generation requires administrator role.")
    return generate_features_batch_with_metrics(
        db,
        as_of=payload.as_of,
        feature_version=payload.feature_version,
        force_recompute=payload.force_recompute,
    )


@router.post("/batch")
def generate_features_batch_endpoint(
    payload: FeatureBatchRequest,
    _user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run batch point-in-time feature generation (Admin role required)."""
    return generate_features_batch_with_metrics(
        db,
        as_of=payload.as_of,
        customer_ids=payload.customer_ids,
        feature_version=payload.feature_version,
        force_recompute=payload.force_recompute,
    )


@router.get("/{customer_id}/history")
def get_customer_feature_history(
    customer_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    total, rows = get_feature_history(db, customer_id, offset=offset, limit=limit)
    return {
        "customer_id": customer_id,
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [
            {
                "snapshot_id": snap.id,
                "as_of": snap.as_of,
                "feature_version": snap.feature_version,
                "observation_status": snap.observation_status,
                "missing_data_flags": json.loads(snap.missing_data_flags_json),
                "features": json.loads(snap.features_json),
                "evidence": json.loads(snap.evidence_json),
                "computed_at": snap.computed_at,
            }
            for snap in rows
        ],
    }


@router.get("/{customer_id}")
def get_features(
    customer_id: str,
    as_of: Optional[str] = Query(default=None),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    snap = get_latest_feature_snapshot(db, customer_id, as_of=as_of)
    return {
        "snapshot_id": snap.id,
        "customer_id": snap.customer_id,
        "as_of": snap.as_of,
        "feature_version": snap.feature_version,
        "observation_status": snap.observation_status,
        "missing_data_flags": json.loads(snap.missing_data_flags_json),
        "features": json.loads(snap.features_json),
        "evidence": json.loads(snap.evidence_json),
        "computed_at": snap.computed_at,
    }
