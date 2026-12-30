"""API endpoints for deterministic context-aware PII classification."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.classification import (
    ClassificationResponse,
    ClassificationSummaryResponse,
)
from app.schemas.common import ErrorResponse
from app.services.classification_service import (
    classify_source,
    get_classification,
    list_all_classifications,
    list_source_classifications,
)

router = APIRouter(tags=["classifications"])


@router.post(
    "/sources/{source_id}/classify",
    response_model=ClassificationSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Classify profiled columns for a data source",
    description=(
        "Runs deterministic, context-aware PII detection and sensitivity assignment "
        "over persisted safe column profiles from the latest completed scan. "
        "Never accesses raw CSV files or stores sample values."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Data source not found."},
        409: {"model": ErrorResponse, "description": "Completed scan/profiles required before classification."},
    },
)
def classify_source_endpoint(
    source_id: str,
    db: Session = Depends(get_db),
) -> ClassificationSummaryResponse:
    """Run context-aware deterministic classification on a scanned data source."""
    return classify_source(db, source_id)


@router.get(
    "/sources/{source_id}/classifications",
    response_model=ClassificationSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="List classifications for a data source",
    description="Returns persisted classification results and aggregate counts for one source.",
    responses={
        404: {"model": ErrorResponse, "description": "Data source not found."},
    },
)
def list_source_classifications_endpoint(
    source_id: str,
    include_inactive: bool = Query(
        default=False,
        description="Include superseded or stale historical classifications.",
    ),
    db: Session = Depends(get_db),
) -> ClassificationSummaryResponse:
    """Retrieve persisted classifications and summary metrics for a source."""
    return list_source_classifications(
        db,
        source_id,
        include_inactive=include_inactive,
    )


@router.get(
    "/classifications",
    response_model=list[ClassificationResponse],
    status_code=status.HTTP_200_OK,
    summary="List classifications across all sources",
    description="Returns active persisted classifications across all registered data sources.",
)
def list_classifications_endpoint(
    include_inactive: bool = Query(
        default=False,
        description="Include superseded or stale historical classifications.",
    ),
    db: Session = Depends(get_db),
) -> list[ClassificationResponse]:
    """List persisted classifications across all sources."""
    return list_all_classifications(db, include_inactive=include_inactive)


@router.get(
    "/classifications/{classification_id}",
    response_model=ClassificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single classification record",
    description="Returns explainable detection evidence, sensitivity, and review status.",
    responses={
        404: {"model": ErrorResponse, "description": "Classification not found."},
    },
)
def get_classification_endpoint(
    classification_id: str,
    db: Session = Depends(get_db),
) -> ClassificationResponse:
    """Retrieve a single classification record by its server-generated ID."""
    return get_classification(db, classification_id)
