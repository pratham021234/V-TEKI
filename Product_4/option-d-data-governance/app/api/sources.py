"""API endpoints for registering, listing, retrieving, and updating data sources."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.common import ErrorResponse
from app.schemas.source import (
    SourceCreateRequest,
    SourceResponse,
    SourceUpdateRequest,
)
from app.services.source_registry import (
    get_source,
    list_sources,
    register_source,
    update_source,
)

router = APIRouter(prefix="/sources", tags=["sources"])


@router.post(
    "",
    response_model=SourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new CSV data source",
    description=(
        "Validates that the CSV file exists strictly inside the approved synthetic "
        "data directory, computes its SHA-256 fingerprint, generates a server-side "
        "source ID, and persists metadata without inventing missing fields."
    ),
    responses={
        400: {"model": ErrorResponse, "description": "Invalid or disallowed file path/type."},
        404: {"model": ErrorResponse, "description": "Dataset file not found inside data directory."},
        409: {"model": ErrorResponse, "description": "Duplicate source path or name."},
        422: {"model": ErrorResponse, "description": "Invalid source metadata or unsupported source_type."},
    },
)
def create_source_endpoint(
    payload: SourceCreateRequest,
    db: Session = Depends(get_db),
) -> SourceResponse:
    """Register a new CSV data source inside the approved data directory."""
    source = register_source(db, payload)
    return SourceResponse.model_validate(source)


@router.get(
    "",
    response_model=list[SourceResponse],
    status_code=status.HTTP_200_OK,
    summary="List registered data sources",
    description="Returns all registered data sources with safe relative paths and scan status.",
)
def list_sources_endpoint(
    db: Session = Depends(get_db),
) -> list[SourceResponse]:
    """List all registered data sources ordered by source ID."""
    return [SourceResponse.model_validate(source) for source in list_sources(db)]


@router.get(
    "/{source_id}",
    response_model=SourceResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a registered data source",
    description="Returns safe metadata, fingerprint, scan status, and timestamps for one source.",
    responses={
        404: {"model": ErrorResponse, "description": "Source not found."},
    },
)
def get_source_endpoint(
    source_id: str,
    db: Session = Depends(get_db),
) -> SourceResponse:
    """Retrieve a single registered data source by its server-generated ID."""
    source = get_source(db, source_id)
    return SourceResponse.model_validate(source)


@router.patch(
    "/{source_id}",
    response_model=SourceResponse,
    status_code=status.HTTP_200_OK,
    summary="Update registered data source metadata",
    description=(
        "Updates mutable governance metadata fields (source_name, owner, description, "
        "access_level, business_purpose). Blank optional values remain null."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Source not found."},
        409: {"model": ErrorResponse, "description": "Updated source_name conflicts with another source."},
        422: {"model": ErrorResponse, "description": "Invalid update payload."},
    },
)
def update_source_endpoint(
    source_id: str,
    payload: SourceUpdateRequest,
    db: Session = Depends(get_db),
) -> SourceResponse:
    """Update metadata fields on an existing registered data source."""
    source = update_source(db, source_id, payload)
    return SourceResponse.model_validate(source)
