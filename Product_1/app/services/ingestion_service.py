"""Idempotent CSV ingestion orchestrator with dependency ordering, normalization, conflict detection, quarantine, and recovery."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import IngestionError, ValidationFailedError
from app.core.logging import get_logger
from app.models.customer import Customer
from app.models.device import Device
from app.models.ingestion import IngestionRun, QuarantineRecord
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.transaction import Transaction
from app.services.audit_service import record_audit
from app.services.data_quality_service import _was_normalized
from app.services.quarantine_service import (
    export_quarantine_snapshot,
    load_existing_quarantine_fingerprints,
    quarantine_record,
)
from app.services.validation_service import (
    validate_csv_headers,
    validate_customer_row,
    validate_device_row,
    validate_login_event_row,
    validate_reviewed_outcome_row,
    validate_transaction_row,
)

logger = get_logger("ingestion")

# Strict foreign-key dependency order
DATASET_FILES: list[tuple[str, str]] = [
    ("customers", "customers.csv"),
    ("devices", "devices.csv"),
    ("login_events", "login_events.csv"),
    ("transactions", "transactions.csv"),
    ("reviewed_outcomes", "reviewed_outcomes.csv"),
]
DATASET_MAP: dict[str, str] = dict(DATASET_FILES)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _next_run_id(db: Session) -> str:
    existing = db.execute(select(IngestionRun.run_id)).scalars().all()
    max_num = 0
    for rid in existing:
        if rid.startswith("ING-"):
            try:
                max_num = max(max_num, int(rid.split("-")[1]))
            except ValueError:
                continue
    return f"ING-{max_num + 1:03d}"


def _read_csv(path: Path, dataset_name: str) -> list[tuple[int, dict[str, str]]]:
    if not path.exists():
        raise IngestionError(
            f"Required source file is missing: {path.name}",
            error_code="missing_source_file",
            details={"file": path.name},
        )
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing_cols = validate_csv_headers(dataset_name, reader.fieldnames)
        if missing_cols:
            raise IngestionError(
                f"Malformed CSV '{path.name}': missing required columns {missing_cols}",
                error_code="malformed_csv_headers",
                details={"file": path.name, "missing_columns": missing_cols},
            )
        return [(idx, dict(row)) for idx, row in enumerate(reader, start=2)]


def _normalize_compare_value(val: Any) -> Any:
    if isinstance(val, Decimal):
        return f"{val.quantize(Decimal('0.01'))}"
    if isinstance(val, float):
        return f"{Decimal(str(val)).quantize(Decimal('0.01'))}"
    return val


def _find_conflicts(existing_obj: Any, candidate: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Compare normalized incoming record fields against an existing persisted ORM row."""
    diffs: dict[str, dict[str, Any]] = {}
    for key, new_val in candidate.items():
        if not hasattr(existing_obj, key):
            continue
        old_val = getattr(existing_obj, key)
        if _normalize_compare_value(old_val) != _normalize_compare_value(new_val):
            diffs[key] = {
                "existing": str(_normalize_compare_value(old_val)),
                "incoming": str(_normalize_compare_value(new_val)),
            }
    return diffs


def recover_stale_running_runs(
    db: Session,
    *,
    actor: str = "system",
    actor_role: str = "admin",
) -> list[str]:
    """Recover any ingestion_runs left in 'running' state after an interrupted process."""
    stale = db.execute(select(IngestionRun).where(IngestionRun.status == "running")).scalars().all()
    recovered: list[str] = []
    now = _utc_now()
    for run in stale:
        run.status = "failed"
        run.completed_at = now
        run.error_message = "Recovered interrupted ingestion run (was left in 'running' state)."
        run.summary_json = json.dumps(
            {"run_id": run.run_id, "status": "failed", "error": run.error_message}
        )
        record_audit(
            db,
            action="ingestion_recovered",
            actor=actor,
            actor_role=actor_role,
            entity_type="ingestion_run",
            entity_id=run.run_id,
            status="recovered",
            details={"reason": "stale_running_state"},
        )
        recovered.append(run.run_id)
    if recovered:
        db.commit()
    return recovered


def _new_stats() -> dict[str, int]:
    return {
        "total": 0,
        "inserted": 0,
        "updated": 0,
        "normalized": 0,
        "duplicates_skipped": 0,
        "conflicts_quarantined": 0,
        "quarantined": 0,
        "quarantined_new": 0,
        "quarantined_existing_skipped": 0,
    }


def run_ingestion(
    db: Session,
    *,
    source_dir: Path | None = None,
    dataset_name: str | None = None,
    triggered_by: str = "system",
    actor_role: str = "admin",
    export_artifacts: bool = True,
) -> dict[str, Any]:
    """Execute an idempotent full (or single-dataset) ingestion run over CSV datasets.

    Respects FK dependency order: customers -> devices -> login_events -> transactions -> reviewed_outcomes.
    Existing records are never silently overwritten; identical repeats are skipped as duplicates,
    and differing records with the same source ID are quarantined as CONFLICTING_EXISTING_RECORD.
    """
    if dataset_name is not None:
        ds_key = dataset_name.strip().lower()
        if ds_key not in DATASET_MAP:
            raise ValidationFailedError(
                f"Unknown dataset_name '{dataset_name}'. Valid options: {sorted(DATASET_MAP.keys())}.",
                error_code="invalid_dataset_name",
            )
        selected_datasets = [(ds_key, DATASET_MAP[ds_key])]
    else:
        selected_datasets = list(DATASET_FILES)

    settings = get_settings()
    raw_dir = (source_dir or settings.raw_data_path).resolve()
    run_id = _next_run_id(db)
    started_at = _utc_now()

    run = IngestionRun(
        run_id=run_id,
        status="running",
        triggered_by=triggered_by,
        source_dir=str(raw_dir),
        started_at=started_at,
        summary_json="{}",
    )
    db.add(run)
    db.commit()

    reason_counts: Counter[str] = Counter()
    dataset_stats: dict[str, dict[str, int]] = {}
    new_quarantine_export: list[dict[str, Any]] = []

    try:
        # Read & validate headers for all selected files BEFORE mutating domain tables
        loaded_rows: dict[str, list[tuple[int, dict[str, str]]]] = {}
        for ds_name, fname in selected_datasets:
            loaded_rows[ds_name] = _read_csv(raw_dir / fname, ds_name)

        existing_fp = load_existing_quarantine_fingerprints(db)

        known_customers = {c.customer_id: c for c in db.execute(select(Customer)).scalars().all()}
        known_devices = {d.device_id: d for d in db.execute(select(Device)).scalars().all()}
        existing_logins = {l.event_id: l for l in db.execute(select(LoginEvent)).scalars().all()}
        existing_txns = {t.transaction_id: t for t in db.execute(select(Transaction)).scalars().all()}
        existing_reviews = {r.review_id: r for r in db.execute(select(ReviewedOutcome)).scalars().all()}

        def record_invalid(
            ds_name: str,
            fname: str,
            row_num: int,
            raw: dict[str, Any],
            reason_code: str,
            reason_desc: str,
            stats: dict[str, int],
        ) -> None:
            stats["quarantined"] += 1
            reason_counts[reason_code] += 1
            is_new, rec = quarantine_record(
                db,
                source_file=fname,
                source_row=row_num,
                record_type=ds_name,
                raw_payload=raw,
                reason_code=reason_code,
                reason_description=reason_desc,
                ingestion_run_id=run_id,
                existing_fingerprints=existing_fp,
            )
            if is_new and rec is not None:
                stats["quarantined_new"] += 1
                new_quarantine_export.append(
                    {
                        "source_file": fname,
                        "source_row": row_num,
                        "record_type": ds_name,
                        "reason_code": reason_code,
                        "reason_description": reason_desc,
                        "raw_payload": raw,
                        "ingestion_run_id": run_id,
                    }
                )
            else:
                stats["quarantined_existing_skipped"] += 1

        def process_entity(
            *,
            ds_name: str,
            fname: str,
            pk_field: str,
            model_cls: Any,
            validator_fn: Any,
            existing_map: dict[str, Any],
        ) -> dict[str, int]:
            stats = _new_stats()
            seen_batch: dict[str, dict[str, Any]] = {}
            for row_num, raw in loaded_rows[ds_name]:
                stats["total"] += 1
                res = validator_fn(raw)
                if not res.valid or res.normalized is None:
                    record_invalid(
                        ds_name,
                        fname,
                        row_num,
                        raw,
                        res.reason_code or "INVALID",
                        res.reason_description or "",
                        stats,
                    )
                    continue
                norm = res.normalized
                pk = norm[pk_field]

                # Check intra-batch duplicate / conflict
                if pk in seen_batch:
                    prior_norm = seen_batch[pk]
                    diffs = {
                        k: {"existing": str(_normalize_compare_value(prior_norm[k])), "incoming": str(_normalize_compare_value(v))}
                        for k, v in norm.items()
                        if _normalize_compare_value(prior_norm.get(k)) != _normalize_compare_value(v)
                    }
                    if diffs:
                        stats["conflicts_quarantined"] += 1
                        record_invalid(
                            ds_name,
                            fname,
                            row_num,
                            raw,
                            "CONFLICTING_EXISTING_RECORD",
                            f"Intra-file conflict for {pk_field}={pk}: differing fields {sorted(diffs.keys())}.",
                            stats,
                        )
                    else:
                        stats["duplicates_skipped"] += 1
                    continue

                # Check persisted DB duplicate / conflict
                if pk in existing_map:
                    diffs = _find_conflicts(existing_map[pk], norm)
                    if diffs:
                        stats["conflicts_quarantined"] += 1
                        record_invalid(
                            ds_name,
                            fname,
                            row_num,
                            raw,
                            "CONFLICTING_EXISTING_RECORD",
                            f"Record conflicts with existing {pk_field}={pk}: differing fields {sorted(diffs.keys())}.",
                            stats,
                        )
                    else:
                        stats["duplicates_skipped"] += 1
                    seen_batch[pk] = norm
                    continue

                obj = model_cls(**norm)
                db.add(obj)
                seen_batch[pk] = norm
                existing_map[pk] = obj
                stats["inserted"] += 1
                if _was_normalized(raw, norm):
                    stats["normalized"] += 1
            return stats

        for ds_name, fname in selected_datasets:
            with db.begin_nested():
                if ds_name == "customers":
                    dataset_stats[ds_name] = process_entity(
                        ds_name=ds_name,
                        fname=fname,
                        pk_field="customer_id",
                        model_cls=Customer,
                        validator_fn=validate_customer_row,
                        existing_map=known_customers,
                    )
                elif ds_name == "devices":
                    dataset_stats[ds_name] = process_entity(
                        ds_name=ds_name,
                        fname=fname,
                        pk_field="device_id",
                        model_cls=Device,
                        validator_fn=lambda r: validate_device_row(r, set(known_customers.keys())),
                        existing_map=known_devices,
                    )
                elif ds_name == "login_events":
                    dataset_stats[ds_name] = process_entity(
                        ds_name=ds_name,
                        fname=fname,
                        pk_field="event_id",
                        model_cls=LoginEvent,
                        validator_fn=lambda r: validate_login_event_row(
                            r, set(known_customers.keys()), set(known_devices.keys())
                        ),
                        existing_map=existing_logins,
                    )
                elif ds_name == "transactions":
                    dataset_stats[ds_name] = process_entity(
                        ds_name=ds_name,
                        fname=fname,
                        pk_field="transaction_id",
                        model_cls=Transaction,
                        validator_fn=lambda r: validate_transaction_row(
                            r, set(known_customers.keys()), set(known_devices.keys())
                        ),
                        existing_map=existing_txns,
                    )
                elif ds_name == "reviewed_outcomes":
                    dataset_stats[ds_name] = process_entity(
                        ds_name=ds_name,
                        fname=fname,
                        pk_field="review_id",
                        model_cls=ReviewedOutcome,
                        validator_fn=lambda r: validate_reviewed_outcome_row(r, set(known_customers.keys())),
                        existing_map=existing_reviews,
                    )

        total_rows = sum(s["total"] for s in dataset_stats.values())
        total_inserted = sum(s["inserted"] for s in dataset_stats.values())
        total_updated = sum(s["updated"] for s in dataset_stats.values())
        total_normalized = sum(s["normalized"] for s in dataset_stats.values())
        total_duplicates = sum(s["duplicates_skipped"] for s in dataset_stats.values())
        total_conflicts = sum(s["conflicts_quarantined"] for s in dataset_stats.values())
        total_quarantined = sum(s["quarantined"] for s in dataset_stats.values())
        total_quarantined_new = sum(s["quarantined_new"] for s in dataset_stats.values())

        summary: dict[str, Any] = {
            "run_id": run_id,
            "dataset_scope": dataset_name.strip().lower() if dataset_name else "all",
            "status": "completed",
            "source_dir": str(raw_dir),
            "customers_inserted": dataset_stats.get("customers", {}).get("inserted", 0),
            "devices_inserted": dataset_stats.get("devices", {}).get("inserted", 0),
            "login_events_inserted": dataset_stats.get("login_events", {}).get("inserted", 0),
            "transactions_inserted": dataset_stats.get("transactions", {}).get("inserted", 0),
            "reviewed_outcomes_inserted": dataset_stats.get("reviewed_outcomes", {}).get("inserted", 0),
            "total_rows_processed": total_rows,
            "total_inserted": total_inserted,
            "total_updated": total_updated,
            "total_normalized": total_normalized,
            "duplicates_skipped": total_duplicates,
            "conflicts_quarantined": total_conflicts,
            "quarantined_records": total_quarantined,
            "quarantined_new": total_quarantined_new,
            "datasets": dataset_stats,
            "quarantine_reason_counts": dict(reason_counts.most_common()),
        }

        run.status = "completed"
        run.completed_at = _utc_now()
        run.summary_json = json.dumps(summary, indent=2)

        record_audit(
            db,
            action="ingestion_completed",
            actor=triggered_by,
            actor_role=actor_role,
            entity_type="ingestion_run",
            entity_id=run_id,
            status="success",
            details={
                "dataset_scope": summary["dataset_scope"],
                "total_rows_processed": total_rows,
                "total_inserted": total_inserted,
                "total_normalized": total_normalized,
                "duplicates_skipped": total_duplicates,
                "conflicts_quarantined": total_conflicts,
                "quarantined_records": total_quarantined,
                "quarantined_new": total_quarantined_new,
            },
        )
        db.commit()

        if export_artifacts and new_quarantine_export:
            export_quarantine_snapshot(settings.quarantine_export_path, run_id, new_quarantine_export)
            _export_processed_summary(settings.processed_data_path, summary)

        logger.info(
            "ingestion completed run_id=%s scope=%s inserted=%d normalized=%d duplicates=%d conflicts=%d quarantined=%d (new=%d)",
            run_id,
            summary["dataset_scope"],
            total_inserted,
            total_normalized,
            total_duplicates,
            total_conflicts,
            total_quarantined,
            total_quarantined_new,
        )
        return summary

    except (IngestionError, ValidationFailedError) as exc:
        db.rollback()
        _mark_run_failed(db, run_id, str(exc), triggered_by, actor_role)
        raise
    except IntegrityError as exc:
        db.rollback()
        logger.error("ingestion unique/fk violation run_id=%s err=%s", run_id, type(exc).__name__)
        _mark_run_failed(db, run_id, "Database constraint violation during ingestion; transaction rolled back.", triggered_by, actor_role)
        raise IngestionError("Database constraint violation during ingestion; transaction rolled back.", status_code=409, error_code="database_constraint_error") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("ingestion database error run_id=%s err=%s", run_id, type(exc).__name__)
        _mark_run_failed(db, run_id, "Database integrity error during ingestion.", triggered_by, actor_role)
        raise IngestionError("Database error during ingestion; transaction rolled back.", status_code=500) from exc
    except Exception:
        db.rollback()
        logger.error("ingestion unexpected error run_id=%s", run_id)
        _mark_run_failed(db, run_id, "Unexpected ingestion failure.", triggered_by, actor_role)
        raise


def _mark_run_failed(db: Session, run_id: str, message: str, actor: str, role: str) -> None:
    try:
        run = db.get(IngestionRun, run_id)
        if run is not None:
            run.status = "failed"
            run.completed_at = _utc_now()
            run.error_message = message
            run.summary_json = json.dumps({"run_id": run_id, "status": "failed", "error": message})
            record_audit(
                db,
                action="ingestion_failed",
                actor=actor,
                actor_role=role,
                entity_type="ingestion_run",
                entity_id=run_id,
                status="failed",
                details={"error": message},
            )
            db.commit()
    except Exception:
        db.rollback()


def _export_processed_summary(processed_dir: Path, summary: dict[str, Any]) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)
    out = processed_dir / f"ingestion_summary_{summary['run_id']}.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")


def get_quarantine_total(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(QuarantineRecord)) or 0
