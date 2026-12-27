"""Idempotent quarantine persistence and export helpers."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ingestion import QuarantineRecord


def compute_quarantine_fingerprint(
    source_file: str,
    source_row: int,
    reason_code: str,
    raw_payload: dict[str, Any],
) -> str:
    canonical = json.dumps(
        {
            "source_file": source_file,
            "source_row": source_row,
            "reason_code": reason_code,
            "raw_payload": raw_payload,
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def quarantine_record(
    db: Session,
    *,
    source_file: str,
    source_row: int,
    record_type: str,
    raw_payload: dict[str, Any],
    reason_code: str,
    reason_description: str,
    ingestion_run_id: str,
    existing_fingerprints: set[str],
) -> tuple[bool, QuarantineRecord | None]:
    """Persist an invalid row unless an identical quarantine fingerprint already exists.

    Returns (is_new, record_or_none).
    """
    fp = compute_quarantine_fingerprint(source_file, source_row, reason_code, raw_payload)
    if fp in existing_fingerprints:
        return False, None

    rec = QuarantineRecord(
        fingerprint=fp,
        source_file=source_file,
        source_row=source_row,
        record_type=record_type,
        raw_payload=json.dumps(raw_payload, sort_keys=True),
        reason_code=reason_code,
        reason_description=reason_description,
        quarantined_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        ingestion_run_id=ingestion_run_id,
    )
    db.add(rec)
    existing_fingerprints.add(fp)
    return True, rec


def load_existing_quarantine_fingerprints(db: Session) -> set[str]:
    rows = db.execute(select(QuarantineRecord.fingerprint)).scalars().all()
    return set(rows)


def export_quarantine_snapshot(export_dir: Path, run_id: str, records: list[dict[str, Any]]) -> Path:
    export_dir.mkdir(parents=True, exist_ok=True)
    out_path = export_dir / f"quarantine_{run_id}.json"
    out_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    return out_path
