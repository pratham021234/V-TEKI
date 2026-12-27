"""Point-in-time feature generation and retrieval endpoints."""

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_any_user
from app.database.connection import get_db
from app.schemas.domain import FeatureGenerateRequest
from app.services.feature_service import (
    generate_and_persist_features,
    generate_features_batch,
    get_latest_feature_snapshot,
)

router = APIRouter(prefix="/features", tags=["Point-in-Time Features"])


@router.post("/generate")
def generate_features(
    payload: FeatureGenerateRequest,
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.customer_id:
        snap, data = generate_and_persist_features(
            db, customer_id=payload.customer_id, as_of=payload.as_of
        )
        return {"snapshot_id": snap.id, **data}

    pairs = generate_features_batch(db, as_of=payload.as_of)
    return {
        "as_of": pairs[0][1]["as_of"] if pairs else payload.as_of,
        "customers_processed": len(pairs),
        "observation_status_distribution": _count_obs([p[1]["observation_status"] for p in pairs]),
    }


def _count_obs(statuses: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in statuses:
        out[s] = out.get(s, 0) + 1
    return out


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
