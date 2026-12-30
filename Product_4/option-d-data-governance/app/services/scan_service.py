"""Scan orchestration service for metadata discovery and safe profiling."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import DataSentinelError, SecurityError
from app.core.security import compute_file_sha256, resolve_safe_data_path
from app.database.connection import utc_now
from app.models import AuditLog, ColumnProfile, ScanRun, SourceColumn
from app.schemas.scan import ScanResponse, SourceProfileResponse
from app.services.metadata_discovery import (
    DiscoveryError,
    discover_and_persist_columns,
)
from app.services.profiler import (
    build_column_profile_response,
    profile_and_persist_dataframe,
)
from app.services.source_registry import get_source

logger = logging.getLogger(__name__)
_SYSTEM_ACTOR = "system"


def _record_scan_audit(
    db: Session,
    *,
    source_id: str,
    scan_id: str,
    action: str,
    previous_status: str | None,
    new_status: str,
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            source_id=source_id,
            finding_id=None,
            actor=_SYSTEM_ACTOR,
            action=action,
            entity_type="scan_run",
            entity_id=scan_id,
            previous_status=previous_status,
            new_status=new_status,
            details=details or {},
        )
    )


def _to_scan_response(scan: ScanRun) -> ScanResponse:
    return ScanResponse(
        scan_id=scan.scan_id,
        source_id=scan.source_id,
        scan_version=scan.scan_version,
        status=scan.status,
        file_hash=scan.file_hash,
        rows_processed=scan.row_count,
        columns_discovered=scan.column_count,
        error_category=scan.error_message,
        started_at=scan.started_at,
        completed_at=scan.completed_at,
    )


def _next_scan_version(db: Session, source_id: str) -> int:
    current_max = db.scalar(
        select(func.max(ScanRun.scan_version)).where(ScanRun.source_id == source_id)
    )
    return int(current_max or 0) + 1


def run_source_scan(
    db: Session,
    source_id: str,
    *,
    allowed_dir: Path | None = None,
) -> ScanResponse:
    """Orchestrate a full discovery and privacy-safe profiling scan for a source."""
    source = get_source(db, source_id)
    previous_source_status = source.scan_status
    scan_id = f"SCAN-{uuid.uuid4().hex[:12].upper()}"
    scan_version = _next_scan_version(db, source.source_id)
    started_at = utc_now()

    scan = ScanRun(
        scan_id=scan_id,
        source_id=source.source_id,
        scan_version=scan_version,
        status="RUNNING",
        file_hash=None,
        row_count=None,
        column_count=None,
        findings_count=0,
        error_message=None,
        started_at=started_at,
        completed_at=None,
    )
    source.scan_status = "RUNNING"
    db.add(scan)
    db.flush()
    _record_scan_audit(
        db,
        source_id=source.source_id,
        scan_id=scan_id,
        action="SCAN_STARTED",
        previous_status=previous_source_status,
        new_status="RUNNING",
        details={"scan_version": scan_version},
    )
    db.commit()

    try:
        resolved_path = resolve_safe_data_path(
            source.file_path,
            allowed_dir=allowed_dir,
            must_exist=True,
        )
        file_hash = compute_file_sha256(resolved_path, allowed_dir=allowed_dir)

        discovery, column_records = discover_and_persist_columns(
            db,
            source_id=source.source_id,
            file_path=resolved_path,
            allowed_dir=allowed_dir,
        )
        profile_and_persist_dataframe(
            db,
            source_id=source.source_id,
            scan_id=scan_id,
            source_fingerprint=file_hash,
            dataframe=discovery.dataframe,
            column_records=column_records,
        )

        completed_at = utc_now()
        scan.file_hash = file_hash
        scan.row_count = discovery.row_count
        scan.column_count = discovery.column_count
        scan.status = "COMPLETED"
        scan.completed_at = completed_at

        source.file_hash = file_hash
        source.scan_status = "COMPLETED"
        source.last_scanned_at = completed_at

        _record_scan_audit(
            db,
            source_id=source.source_id,
            scan_id=scan_id,
            action="SCAN_COMPLETED",
            previous_status="RUNNING",
            new_status="COMPLETED",
            details={
                "scan_version": scan_version,
                "rows_processed": discovery.row_count,
                "columns_discovered": discovery.column_count,
            },
        )
        db.commit()
        db.refresh(scan)
        logger.info(
            "Scan %s completed for %s (%d rows, %d columns).",
            scan_id,
            source.source_id,
            discovery.row_count,
            discovery.column_count,
        )
        return _to_scan_response(scan)

    except (SecurityError, DiscoveryError) as exc:
        db.rollback()
        error_category = (
            exc.error_category
            if isinstance(exc, DiscoveryError)
            else exc.error_code.upper()
        )
        _mark_scan_failed(
            db,
            scan_id=scan_id,
            source_id=source_id,
            error_category=error_category,
        )
        raise DataSentinelError(
            exc.message,
            status_code=exc.status_code,
            error_code=exc.error_code,
        ) from exc

    except Exception as exc:
        db.rollback()
        logger.exception("Unexpected failure while scanning source %s.", source_id)
        _mark_scan_failed(
            db,
            scan_id=scan_id,
            source_id=source_id,
            error_category="SCAN_ERROR",
        )
        raise DataSentinelError(
            "Scan failed due to an unexpected internal error.",
            status_code=500,
            error_code="scan_error",
        ) from exc


def _mark_scan_failed(
    db: Session,
    *,
    scan_id: str,
    source_id: str,
    error_category: str,
) -> None:
    """Record safe FAILED status without leaking raw exception strings."""
    scan = db.get(ScanRun, scan_id)
    source = get_source(db, source_id)
    completed_at = utc_now()

    if scan is not None:
        scan.status = "FAILED"
        scan.error_message = error_category
        scan.completed_at = completed_at

    source.scan_status = "FAILED"
    _record_scan_audit(
        db,
        source_id=source_id,
        scan_id=scan_id,
        action="SCAN_FAILED",
        previous_status="RUNNING",
        new_status="FAILED",
        details={"error_category": error_category},
    )
    db.commit()


def get_scan(db: Session, scan_id: str) -> ScanResponse:
    """Retrieve a single scan execution record or raise 404."""
    scan = db.get(ScanRun, scan_id)
    if scan is None:
        raise DataSentinelError(
            f"Scan '{scan_id}' was not found.",
            status_code=404,
            error_code="scan_not_found",
        )
    return _to_scan_response(scan)


def list_source_scans(db: Session, source_id: str) -> list[ScanResponse]:
    """Return scan history for a registered source, newest version first."""
    get_source(db, source_id)
    scans = db.scalars(
        select(ScanRun)
        .where(ScanRun.source_id == source_id)
        .order_by(ScanRun.scan_version.desc())
    ).all()
    return [_to_scan_response(scan) for scan in scans]


def get_latest_source_profile(db: Session, source_id: str) -> SourceProfileResponse:
    """Return persisted profiling results for the latest COMPLETED scan."""
    get_source(db, source_id)
    latest_scan = db.scalar(
        select(ScanRun)
        .where(
            ScanRun.source_id == source_id,
            ScanRun.status == "COMPLETED",
        )
        .order_by(ScanRun.scan_version.desc())
        .limit(1)
    )
    if latest_scan is None:
        raise DataSentinelError(
            f"No completed scan profile exists for source '{source_id}'.",
            status_code=404,
            error_code="profile_not_found",
        )

    rows = db.execute(
        select(ColumnProfile, SourceColumn)
        .join(SourceColumn, ColumnProfile.column_id == SourceColumn.column_id)
        .where(ColumnProfile.scan_id == latest_scan.scan_id)
        .order_by(SourceColumn.ordinal_position.asc())
    ).all()

    columns = [
        build_column_profile_response(profile, column)
        for profile, column in rows
    ]
    return SourceProfileResponse(
        source_id=source_id,
        scan_id=latest_scan.scan_id,
        scan_version=latest_scan.scan_version,
        file_hash=latest_scan.file_hash,
        row_count=int(latest_scan.row_count or 0),
        column_count=len(columns),
        scanned_at=latest_scan.completed_at,
        columns=columns,
    )
