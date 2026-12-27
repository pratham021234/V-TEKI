"""Ingestion runs, dataset manifest, quality profiling, and quarantine explorer endpoints."""

import json
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, require_admin, require_any_user
from app.config import get_settings
from app.core.exceptions import NotFoundError, ValidationFailedError
from app.database.connection import get_db
from app.models.customer import Customer
from app.models.device import Device
from app.models.ingestion import IngestionRun, QuarantineRecord
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.transaction import Transaction
from app.schemas.ingestion import IngestionRunRequest
from app.services.data_quality_service import generate_data_quality_report
from app.services.ingestion_service import run_ingestion

router = APIRouter(prefix="/ingestion", tags=["Ingestion & Data Quality"])


@router.post("/run")
def trigger_ingestion(
    payload: IngestionRunRequest = IngestionRunRequest(),
    current_user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Trigger an idempotent full or single-dataset ingestion run (Admin role required)."""
    source_path: Optional[Path] = None
    if payload.source_dir:
        candidate = Path(payload.source_dir).resolve()
        settings = get_settings()
        allowed_root = settings.raw_data_path.parent.resolve()
        if not str(candidate).startswith(str(allowed_root)):
            raise ValidationFailedError(
                "Custom source_dir must reside within the application data directory.",
                error_code="invalid_source_dir",
            )
        source_path = candidate

    return run_ingestion(
        db,
        source_dir=source_path,
        dataset_name=payload.dataset_name,
        triggered_by=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/runs")
def list_ingestion_runs(
    status: Optional[str] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(IngestionRun)
    count_stmt = select(func.count()).select_from(IngestionRun)
    if status:
        stmt = stmt.where(IngestionRun.status == status.strip().lower())
        count_stmt = count_stmt.where(IngestionRun.status == status.strip().lower())

    total = db.scalar(count_stmt) or 0
    rows = db.execute(
        stmt.order_by(IngestionRun.started_at.desc(), IngestionRun.run_id.desc())
        .offset(offset)
        .limit(limit)
    ).scalars().all()
    return {
        "items": [
            {
                "run_id": r.run_id,
                "status": r.status,
                "triggered_by": r.triggered_by,
                "source_dir": r.source_dir,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
                "summary": json.loads(r.summary_json) if r.summary_json else {},
                "error_message": r.error_message,
            }
            for r in rows
        ],
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.get("/runs/{run_id}")
def get_ingestion_run(
    run_id: str,
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    r = db.get(IngestionRun, run_id)
    if r is None:
        raise NotFoundError(f"Ingestion run '{run_id}' was not found.", error_code="ingestion_run_not_found")
    return {
        "run_id": r.run_id,
        "status": r.status,
        "triggered_by": r.triggered_by,
        "source_dir": r.source_dir,
        "started_at": r.started_at,
        "completed_at": r.completed_at,
        "summary": json.loads(r.summary_json) if r.summary_json else {},
        "error_message": r.error_message,
    }


@router.get("/quarantine")
def list_quarantine_records(
    source_file: Optional[str] = Query(default=None),
    dataset: Optional[str] = Query(default=None),
    reason_code: Optional[str] = Query(default=None),
    run_id: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    _user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Explore quarantined records with traceable failure reasons (Admin role required)."""
    stmt = select(QuarantineRecord)
    count_stmt = select(func.count()).select_from(QuarantineRecord)
    if source_file:
        stmt = stmt.where(QuarantineRecord.source_file == source_file)
        count_stmt = count_stmt.where(QuarantineRecord.source_file == source_file)
    if dataset:
        stmt = stmt.where(QuarantineRecord.record_type == dataset.strip().lower())
        count_stmt = count_stmt.where(QuarantineRecord.record_type == dataset.strip().lower())
    if reason_code:
        stmt = stmt.where(QuarantineRecord.reason_code == reason_code)
        count_stmt = count_stmt.where(QuarantineRecord.reason_code == reason_code)
    if run_id:
        stmt = stmt.where(QuarantineRecord.ingestion_run_id == run_id)
        count_stmt = count_stmt.where(QuarantineRecord.ingestion_run_id == run_id)
    if search:
        like_term = f"%{search.strip()}%"
        stmt = stmt.where(QuarantineRecord.raw_payload.ilike(like_term))
        count_stmt = count_stmt.where(QuarantineRecord.raw_payload.ilike(like_term))

    total = db.scalar(count_stmt) or 0
    rows = db.execute(
        stmt.order_by(QuarantineRecord.id.asc()).offset(offset).limit(limit)
    ).scalars().all()

    reason_rows = db.execute(
        select(QuarantineRecord.reason_code, func.count())
        .group_by(QuarantineRecord.reason_code)
        .order_by(func.count().desc())
    ).all()
    file_rows = db.execute(
        select(QuarantineRecord.source_file, func.count())
        .group_by(QuarantineRecord.source_file)
        .order_by(QuarantineRecord.source_file.asc())
    ).all()

    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "reason_breakdown": [{"reason_code": rc, "count": cnt} for rc, cnt in reason_rows],
        "file_breakdown": [{"source_file": sf, "count": cnt} for sf, cnt in file_rows],
        "items": [
            {
                "id": q.id,
                "source_file": q.source_file,
                "source_row": q.source_row,
                "record_type": q.record_type,
                "raw_payload": json.loads(q.raw_payload) if q.raw_payload else {},
                "reason_code": q.reason_code,
                "reason_description": q.reason_description,
                "quarantined_at": q.quarantined_at,
                "ingestion_run_id": q.ingestion_run_id,
            }
            for q in rows
        ],
    }


@router.get("/quarantine/{record_id}")
def get_quarantine_record(
    record_id: int,
    _user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve a single quarantined record by ID (Admin role required)."""
    q = db.get(QuarantineRecord, record_id)
    if q is None:
        raise NotFoundError(f"Quarantine record #{record_id} was not found.", error_code="quarantine_record_not_found")
    return {
        "id": q.id,
        "source_file": q.source_file,
        "source_row": q.source_row,
        "record_type": q.record_type,
        "raw_payload": json.loads(q.raw_payload) if q.raw_payload else {},
        "reason_code": q.reason_code,
        "reason_description": q.reason_description,
        "quarantined_at": q.quarantined_at,
        "ingestion_run_id": q.ingestion_run_id,
    }


@router.get("/quality")
def get_ingestion_quality(
    _user: CurrentUser = Depends(require_any_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return live raw-dataset quality report paired with current persisted database counts."""
    raw_report = generate_data_quality_report(get_settings().raw_data_path)
    db_counts = {
        "customers": db.scalar(select(func.count()).select_from(Customer)) or 0,
        "devices": db.scalar(select(func.count()).select_from(Device)) or 0,
        "login_events": db.scalar(select(func.count()).select_from(LoginEvent)) or 0,
        "transactions": db.scalar(select(func.count()).select_from(Transaction)) or 0,
        "reviewed_outcomes": db.scalar(select(func.count()).select_from(ReviewedOutcome)) or 0,
        "quarantine_records": db.scalar(select(func.count()).select_from(QuarantineRecord)) or 0,
        "ingestion_runs": db.scalar(select(func.count()).select_from(IngestionRun)) or 0,
    }
    return {**raw_report, "database_counts": db_counts}


@router.get("/manifest")
def get_dataset_manifest(
    _user: CurrentUser = Depends(require_any_user),
) -> dict[str, Any]:
    """Return synthetic dataset manifest metadata if present."""
    manifest_path = get_settings().raw_data_path / "dataset_manifest.json"
    if not manifest_path.exists():
        raise NotFoundError("Dataset manifest not found. Run scripts/generate_data.py first.")
    return json.loads(manifest_path.read_text(encoding="utf-8"))
