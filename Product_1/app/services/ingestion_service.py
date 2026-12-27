"""Idempotent CSV ingestion pipeline with validation, quarantine, and run history."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import IngestionError
from app.core.logging import get_logger
from app.models.customer import Customer
from app.models.device import Device
from app.models.ingestion import IngestionRun, QuarantineRecord
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.transaction import Transaction
from app.services.audit_service import record_audit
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

DATASET_FILES = [
    ("customers", "customers.csv"),
    ("devices", "devices.csv"),
    ("login_events", "login_events.csv"),
    ("transactions", "transactions.csv"),
    ("reviewed_outcomes", "reviewed_outcomes.csv"),
]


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


def run_ingestion(
    db: Session,
    *,
    source_dir: Path | None = None,
    triggered_by: str = "system",
    actor_role: str = "admin",
    export_artifacts: bool = True,
) -> dict[str, Any]:
    """Execute a full idempotent ingestion run over all five CSV datasets."""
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
        # Read & validate headers for all files BEFORE mutating domain tables
        loaded_rows: dict[str, list[tuple[int, dict[str, str]]]] = {}
        for ds_name, fname in DATASET_FILES:
            loaded_rows[ds_name] = _read_csv(raw_dir / fname, ds_name)

        existing_fp = load_existing_quarantine_fingerprints(db)

        known_customers = set(db.execute(select(Customer.customer_id)).scalars().all())
        known_devices = set(db.execute(select(Device.device_id)).scalars().all())
        existing_logins = set(db.execute(select(LoginEvent.event_id)).scalars().all())
        existing_txns = set(db.execute(select(Transaction.transaction_id)).scalars().all())
        existing_reviews = set(db.execute(select(ReviewedOutcome.review_id)).scalars().all())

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

        # 1. Customers
        stats_c = {"total": 0, "inserted": 0, "duplicates_skipped": 0, "quarantined": 0, "quarantined_new": 0, "quarantined_existing_skipped": 0}
        seen_c: set[str] = set()
        for row_num, raw in loaded_rows["customers"]:
            stats_c["total"] += 1
            res = validate_customer_row(raw)
            if not res.valid or res.normalized is None:
                record_invalid("customers", "customers.csv", row_num, raw, res.reason_code or "INVALID", res.reason_description or "", stats_c)
                continue
            cid = res.normalized["customer_id"]
            if cid in seen_c or cid in known_customers:
                stats_c["duplicates_skipped"] += 1
                seen_c.add(cid)
                continue
            db.add(Customer(**res.normalized))
            seen_c.add(cid)
            known_customers.add(cid)
            stats_c["inserted"] += 1
        dataset_stats["customers"] = stats_c
        db.flush()

        # 2. Devices
        stats_d = {"total": 0, "inserted": 0, "duplicates_skipped": 0, "quarantined": 0, "quarantined_new": 0, "quarantined_existing_skipped": 0}
        seen_d: set[str] = set()
        for row_num, raw in loaded_rows["devices"]:
            stats_d["total"] += 1
            res = validate_device_row(raw, known_customers)
            if not res.valid or res.normalized is None:
                record_invalid("devices", "devices.csv", row_num, raw, res.reason_code or "INVALID", res.reason_description or "", stats_d)
                continue
            did = res.normalized["device_id"]
            if did in seen_d or did in known_devices:
                stats_d["duplicates_skipped"] += 1
                seen_d.add(did)
                continue
            db.add(Device(**res.normalized))
            seen_d.add(did)
            known_devices.add(did)
            stats_d["inserted"] += 1
        dataset_stats["devices"] = stats_d
        db.flush()

        # 3. Login events
        stats_l = {"total": 0, "inserted": 0, "duplicates_skipped": 0, "quarantined": 0, "quarantined_new": 0, "quarantined_existing_skipped": 0}
        seen_l: set[str] = set()
        for row_num, raw in loaded_rows["login_events"]:
            stats_l["total"] += 1
            res = validate_login_event_row(raw, known_customers, known_devices)
            if not res.valid or res.normalized is None:
                record_invalid("login_events", "login_events.csv", row_num, raw, res.reason_code or "INVALID", res.reason_description or "", stats_l)
                continue
            eid = res.normalized["event_id"]
            if eid in seen_l or eid in existing_logins:
                stats_l["duplicates_skipped"] += 1
                seen_l.add(eid)
                continue
            db.add(LoginEvent(**res.normalized))
            seen_l.add(eid)
            existing_logins.add(eid)
            stats_l["inserted"] += 1
        dataset_stats["login_events"] = stats_l

        # 4. Transactions
        stats_t = {"total": 0, "inserted": 0, "duplicates_skipped": 0, "quarantined": 0, "quarantined_new": 0, "quarantined_existing_skipped": 0}
        seen_t: set[str] = set()
        for row_num, raw in loaded_rows["transactions"]:
            stats_t["total"] += 1
            res = validate_transaction_row(raw, known_customers, known_devices)
            if not res.valid or res.normalized is None:
                record_invalid("transactions", "transactions.csv", row_num, raw, res.reason_code or "INVALID", res.reason_description or "", stats_t)
                continue
            tid = res.normalized["transaction_id"]
            if tid in seen_t or tid in existing_txns:
                stats_t["duplicates_skipped"] += 1
                seen_t.add(tid)
                continue
            db.add(Transaction(**res.normalized))
            seen_t.add(tid)
            existing_txns.add(tid)
            stats_t["inserted"] += 1
        dataset_stats["transactions"] = stats_t

        # 5. Reviewed outcomes (post-period retrospective labels)
        stats_r = {"total": 0, "inserted": 0, "duplicates_skipped": 0, "quarantined": 0, "quarantined_new": 0, "quarantined_existing_skipped": 0}
        seen_r: set[str] = set()
        for row_num, raw in loaded_rows["reviewed_outcomes"]:
            stats_r["total"] += 1
            res = validate_reviewed_outcome_row(raw, known_customers)
            if not res.valid or res.normalized is None:
                record_invalid("reviewed_outcomes", "reviewed_outcomes.csv", row_num, raw, res.reason_code or "INVALID", res.reason_description or "", stats_r)
                continue
            rid = res.normalized["review_id"]
            if rid in seen_r or rid in existing_reviews:
                stats_r["duplicates_skipped"] += 1
                seen_r.add(rid)
                continue
            db.add(ReviewedOutcome(**res.normalized))
            seen_r.add(rid)
            existing_reviews.add(rid)
            stats_r["inserted"] += 1
        dataset_stats["reviewed_outcomes"] = stats_r

        total_rows = sum(s["total"] for s in dataset_stats.values())
        total_inserted = sum(s["inserted"] for s in dataset_stats.values())
        total_duplicates = sum(s["duplicates_skipped"] for s in dataset_stats.values())
        total_quarantined = sum(s["quarantined"] for s in dataset_stats.values())
        total_quarantined_new = sum(s["quarantined_new"] for s in dataset_stats.values())

        summary: dict[str, Any] = {
            "run_id": run_id,
            "status": "completed",
            "source_dir": str(raw_dir),
            "customers_inserted": stats_c["inserted"],
            "devices_inserted": stats_d["inserted"],
            "login_events_inserted": stats_l["inserted"],
            "transactions_inserted": stats_t["inserted"],
            "reviewed_outcomes_inserted": stats_r["inserted"],
            "total_rows_processed": total_rows,
            "total_inserted": total_inserted,
            "duplicates_skipped": total_duplicates,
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
                "total_rows_processed": total_rows,
                "total_inserted": total_inserted,
                "duplicates_skipped": total_duplicates,
                "quarantined_records": total_quarantined,
                "quarantined_new": total_quarantined_new,
            },
        )
        db.commit()

        if export_artifacts and new_quarantine_export:
            export_quarantine_snapshot(settings.quarantine_export_path, run_id, new_quarantine_export)
            _export_processed_summary(settings.processed_data_path, summary)

        logger.info(
            "ingestion completed run_id=%s inserted=%d duplicates=%d quarantined=%d (new=%d)",
            run_id,
            total_inserted,
            total_duplicates,
            total_quarantined,
            total_quarantined_new,
        )
        return summary

    except IngestionError as exc:
        db.rollback()
        _mark_run_failed(db, run_id, str(exc), triggered_by, actor_role)
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("ingestion database error run_id=%s err=%s", run_id, type(exc).__name__)
        _mark_run_failed(db, run_id, "Database integrity error during ingestion.", triggered_by, actor_role)
        raise IngestionError("Database error during ingestion; transaction rolled back.", status_code=500) from exc
    except Exception as exc:
        db.rollback()
        logger.error("ingestion unexpected error run_id=%s err=%s", run_id, type(exc).__name__)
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
    return len(db.execute(select(QuarantineRecord.id)).scalars().all())
