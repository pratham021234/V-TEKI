"""Service layer for registering, querying, and updating data sources."""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import DataSentinelError
from app.core.security import (
    compute_file_sha256,
    resolve_safe_data_path,
    to_safe_relative_path,
)
from app.models import AuditLog, DataSource
from app.schemas.source import SourceCreateRequest, SourceUpdateRequest

logger = logging.getLogger(__name__)

_SOURCE_ID_RE = re.compile(r"^SRC-(\d+)$")
_SYSTEM_ACTOR = "system"


def _generate_source_id(db: Session) -> str:
    """Generate the next sequential server-side source ID (e.g., ``SRC-001``)."""
    existing_ids = db.scalars(select(DataSource.source_id)).all()
    max_num = 0
    for sid in existing_ids:
        match = _SOURCE_ID_RE.match(sid)
        if match:
            max_num = max(max_num, int(match.group(1)))
    candidate = f"SRC-{max_num + 1:03d}"
    if candidate in existing_ids:
        return f"SRC-{uuid.uuid4().hex[:8].upper()}"
    return candidate


def _record_source_audit(
    db: Session,
    *,
    source_id: str,
    action: str,
    previous_status: str | None = None,
    new_status: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            source_id=source_id,
            finding_id=None,
            actor=_SYSTEM_ACTOR,
            action=action,
            entity_type="data_source",
            entity_id=source_id,
            previous_status=previous_status,
            new_status=new_status,
            details=details or {},
        )
    )


def register_source(
    db: Session,
    payload: SourceCreateRequest,
    *,
    allowed_dir: Path | None = None,
) -> DataSource:
    """Validate and persist a new data source registration.

    Missing optional metadata fields remain ``None`` and are never fabricated.
    """
    resolved_path = resolve_safe_data_path(
        payload.file_path,
        allowed_dir=allowed_dir,
        must_exist=True,
    )
    safe_rel_path = to_safe_relative_path(resolved_path, allowed_dir=allowed_dir)

    # Reject duplicate registrations by normalized file path or source name (case-insensitive).
    existing_by_path = db.scalar(
        select(DataSource).where(DataSource.file_path == safe_rel_path)
    )
    if existing_by_path is not None:
        raise DataSentinelError(
            "A data source is already registered for this dataset path.",
            status_code=409,
            error_code="duplicate_source_path",
        )

    existing_by_name = db.scalar(
        select(DataSource).where(
            func.lower(DataSource.source_name) == payload.source_name.lower()
        )
    )
    if existing_by_name is not None:
        raise DataSentinelError(
            "A data source with this name is already registered.",
            status_code=409,
            error_code="duplicate_source_name",
        )

    file_hash = compute_file_sha256(resolved_path, allowed_dir=allowed_dir)
    source_id = _generate_source_id(db)

    source = DataSource(
        source_id=source_id,
        source_name=payload.source_name,
        source_type=payload.source_type,
        file_path=safe_rel_path,
        owner=payload.owner,
        description=payload.description,
        access_level=payload.access_level,
        business_purpose=payload.business_purpose,
        file_hash=file_hash,
        scan_status="PENDING",
    )
    db.add(source)
    db.flush()
    _record_source_audit(
        db,
        source_id=source_id,
        action="SOURCE_REGISTERED",
        previous_status=None,
        new_status="PENDING",
        details={
            "source_type": source.source_type,
            "file_path": safe_rel_path,
            "has_owner": source.owner is not None,
            "has_description": source.description is not None,
            "has_business_purpose": source.business_purpose is not None,
        },
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DataSentinelError(
            "Duplicate data source registration detected.",
            status_code=409,
            error_code="duplicate_source",
        ) from exc

    db.refresh(source)
    logger.info("Registered data source %s (%s).", source.source_id, source.source_type)
    return source


def list_sources(db: Session) -> list[DataSource]:
    """Return all registered data sources ordered by source_id."""
    return list(db.scalars(select(DataSource).order_by(DataSource.source_id.asc())).all())


def get_source(db: Session, source_id: str) -> DataSource:
    """Retrieve a single registered data source or raise 404."""
    source = db.get(DataSource, source_id)
    if source is None:
        raise DataSentinelError(
            f"Data source '{source_id}' was not found.",
            status_code=404,
            error_code="source_not_found",
        )
    return source


def update_source(
    db: Session,
    source_id: str,
    payload: SourceUpdateRequest,
) -> DataSource:
    """Update mutable metadata fields on an existing registered data source."""
    source = get_source(db, source_id)
    fields_to_update = payload.model_fields_set
    if not fields_to_update:
        return source

    if "source_name" in fields_to_update:
        new_name = payload.source_name
        if new_name is None:
            raise DataSentinelError(
                "source_name cannot be set to null.",
                status_code=422,
                error_code="invalid_source_name",
            )
        conflict = db.scalar(
            select(DataSource).where(
                func.lower(DataSource.source_name) == new_name.lower(),
                DataSource.source_id != source_id,
            )
        )
        if conflict is not None:
            raise DataSentinelError(
                "Another data source already uses this name.",
                status_code=409,
                error_code="duplicate_source_name",
            )
        source.source_name = new_name

    for optional_field in ("owner", "description", "access_level", "business_purpose"):
        if optional_field in fields_to_update:
            setattr(source, optional_field, getattr(payload, optional_field))

    _record_source_audit(
        db,
        source_id=source.source_id,
        action="SOURCE_UPDATED",
        previous_status=source.scan_status,
        new_status=source.scan_status,
        details={"updated_fields": sorted(fields_to_update)},
    )
    db.commit()
    db.refresh(source)
    logger.info("Updated metadata for source %s.", source.source_id)
    return source
