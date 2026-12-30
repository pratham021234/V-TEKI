"""API endpoints for triggering scans, viewing profiles, and inspecting scan history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.common import ErrorResponse
from app.schemas.scan import ScanResponse, SourceProfileResponse
from app.services.scan_service import (
    get_latest_source_profile,
    get_scan,
    list_source_scans,
    run_source_scan,
)

router = APIRouter(tags=["scans"])


@router.post(
    "/sources/{source_id}/scan",
    response_model=ScanResponse,
    status_code=status.HTTP_200_OK,
    summary="Run metadata discovery and profiling scan",
    description=(
        "Inspects the registered CSV file strictly in memory, upserts discovered "
        "column metadata, computes privacy-safe aggregate statistics, persists the "
        "profile, and records the scan run outcome."
    ),
    responses={
        400: {"model": ErrorResponse, "description": "Disallowed file path or type."},
        404: {"model": ErrorResponse, "description": "Source or dataset file not found."},
        422: {"model": ErrorResponse, "description": "Empty, malformed, or invalid CSV content."},
    },
)
def scan_source_endpoint(
    source_id: str,
    db: Session = Depends(get_db),
) -> ScanResponse:
    """Execute a metadata discovery and safe profiling scan for a data source."""
    return run_source_scan(db, source_id)


@router.get(
    "/sources/{source_id}/profile",
    response_model=SourceProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve persisted column profiling results",
    description=(
        "Returns aggregate column statistics from the latest completed scan for the "
        "specified source. Raw sensitive sample values are never returned."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Source or completed profile not found."},
    },
)
def get_source_profile_endpoint(
    source_id: str,
    db: Session = Depends(get_db),
) -> SourceProfileResponse:
    """Retrieve the latest completed aggregate profiling results for a source."""
    return get_latest_source_profile(db, source_id)


@router.get(
    "/sources/{source_id}/scans",
    response_model=list[ScanResponse],
    status_code=status.HTTP_200_OK,
    summary="List scan history for a source",
    description="Returns historical scan execution records for a source, newest first.",
    responses={
        404: {"model": ErrorResponse, "description": "Source not found."},
    },
)
def list_source_scans_endpoint(
    source_id: str,
    db: Session = Depends(get_db),
) -> list[ScanResponse]:
    """List scan execution history for a registered data source."""
    return list_source_scans(db, source_id)


@router.get(
    "/scans/{scan_id}",
    response_model=ScanResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a scan execution record",
    description="Returns status, fingerprint, row/column counts, and safe error category for one scan.",
    responses={
        404: {"model": ErrorResponse, "description": "Scan not found."},
    },
)
def get_scan_endpoint(
    scan_id: str,
    db: Session = Depends(get_db),
) -> ScanResponse:
    """Retrieve a single scan execution summary by scan ID."""
    return get_scan(db, scan_id)
