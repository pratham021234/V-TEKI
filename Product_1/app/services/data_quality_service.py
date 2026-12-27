"""Standalone read-only data quality profiling & scoring service for raw CSV datasets.

Distinguishes:
  - valid_clean: valid without any normalization changes
  - normalized: valid after whitespace/casing/enum/timestamp normalization
  - duplicate: duplicate source identifier (not silently inserted twice)
  - rejected_quarantined: invalid row preserved with explicit reason code

Quality Score Formula (transparent, deterministic):
  quality_score = round(100.0 * (valid_clean + normalized) / total_received, 2)
  (0.0 when total_received == 0)
"""

from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.services.validation_service import (
    validate_csv_headers,
    validate_customer_row,
    validate_device_row,
    validate_login_event_row,
    validate_reviewed_outcome_row,
    validate_transaction_row,
)


QUALITY_SCORE_FORMULA = "round(100.0 * (valid_clean + normalized) / total_received, 2)"

MISSING_ID_REASONS = {
    "MISSING_CUSTOMER_ID",
    "MISSING_DEVICE_ID",
    "MISSING_EVENT_ID",
    "MISSING_TRANSACTION_ID",
    "MISSING_REVIEW_ID",
    "MISSING_DEVICE_FINGERPRINT",
}
INVALID_TS_REASONS = {"INVALID_TIMESTAMP", "INVALID_TIME_RANGE", "PRE_PERIOD_REVIEW_DATE"}
INVALID_REF_REASONS = {"UNKNOWN_CUSTOMER_REFERENCE", "UNKNOWN_DEVICE_REFERENCE"}


def _was_normalized(raw: dict[str, Any], normalized: dict[str, Any]) -> bool:
    """Detect whether a valid row required whitespace, casing, enum, or timestamp normalization."""
    for key, norm_val in normalized.items():
        if key not in raw:
            continue
        raw_val = raw.get(key)
        if isinstance(norm_val, bool):
            continue
        if isinstance(norm_val, (float, Decimal)):
            try:
                if abs(Decimal(str(raw_val).strip()) - Decimal(str(norm_val))) > Decimal("0.0001"):
                    return True
            except Exception:
                return True
            continue
        if str(raw_val) != str(norm_val):
            return True
    return False


def _read_dataset_rows(path: Path, dataset_name: str) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = validate_csv_headers(dataset_name, reader.fieldnames)
        rows = [dict(r) for r in reader]
    return missing, rows


def _init_dataset_metrics(dataset_name: str, file_name: str) -> dict[str, Any]:
    return {
        "dataset_name": dataset_name,
        "file_name": file_name,
        "missing_required_columns": [],
        "total_received": 0,
        "valid_clean": 0,
        "normalized": 0,
        "rejected_quarantined": 0,
        "duplicates": 0,
        "missing_identifier_count": 0,
        "invalid_timestamp_count": 0,
        "invalid_relationship_count": 0,
        "rejection_reason_counts": {},
        "quality_score": 0.0,
        "strict_clean_pct": 0.0,
    }


def _finalize_metrics(m: dict[str, Any], reasons: Counter[str]) -> dict[str, Any]:
    total = m["total_received"]
    usable = m["valid_clean"] + m["normalized"]
    m["rejection_reason_counts"] = dict(reasons.most_common())
    m["quality_score"] = round(100.0 * usable / total, 2) if total else 0.0
    m["strict_clean_pct"] = round(100.0 * m["valid_clean"] / total, 2) if total else 0.0
    return m


def _record_rejection(m: dict[str, Any], reasons: Counter[str], code: str) -> None:
    m["rejected_quarantined"] += 1
    reasons[code] += 1
    if code in MISSING_ID_REASONS:
        m["missing_identifier_count"] += 1
    if code in INVALID_TS_REASONS:
        m["invalid_timestamp_count"] += 1
    if code in INVALID_REF_REASONS:
        m["invalid_relationship_count"] += 1


def generate_data_quality_report(raw_dir: Path | None = None) -> dict[str, Any]:
    """Profile all five raw CSV datasets without mutating the SQLite database."""
    target_dir = (raw_dir or get_settings().raw_data_path).resolve()
    datasets_report: dict[str, dict[str, Any]] = {}

    known_customers: set[str] = set()
    known_devices: set[str] = set()

    # 1. Customers
    m_c = _init_dataset_metrics("customers", "customers.csv")
    r_c: Counter[str] = Counter()
    missing_cols, rows = _read_dataset_rows(target_dir / "customers.csv", "customers")
    m_c["missing_required_columns"] = missing_cols
    seen_c: set[str] = set()
    for raw in rows:
        m_c["total_received"] += 1
        res = validate_customer_row(raw)
        if not res.valid or res.normalized is None:
            _record_rejection(m_c, r_c, res.reason_code or "INVALID")
            continue
        cid = res.normalized["customer_id"]
        if cid in seen_c:
            m_c["duplicates"] += 1
            continue
        seen_c.add(cid)
        known_customers.add(cid)
        if _was_normalized(raw, res.normalized):
            m_c["normalized"] += 1
        else:
            m_c["valid_clean"] += 1
    datasets_report["customers"] = _finalize_metrics(m_c, r_c)

    # 2. Devices
    m_d = _init_dataset_metrics("devices", "devices.csv")
    r_d: Counter[str] = Counter()
    missing_cols, rows = _read_dataset_rows(target_dir / "devices.csv", "devices")
    m_d["missing_required_columns"] = missing_cols
    seen_d: set[str] = set()
    for raw in rows:
        m_d["total_received"] += 1
        res = validate_device_row(raw, known_customers)
        if not res.valid or res.normalized is None:
            _record_rejection(m_d, r_d, res.reason_code or "INVALID")
            continue
        did = res.normalized["device_id"]
        if did in seen_d:
            m_d["duplicates"] += 1
            continue
        seen_d.add(did)
        known_devices.add(did)
        if _was_normalized(raw, res.normalized):
            m_d["normalized"] += 1
        else:
            m_d["valid_clean"] += 1
    datasets_report["devices"] = _finalize_metrics(m_d, r_d)

    # 3. Login Events
    m_l = _init_dataset_metrics("login_events", "login_events.csv")
    r_l: Counter[str] = Counter()
    missing_cols, rows = _read_dataset_rows(target_dir / "login_events.csv", "login_events")
    m_l["missing_required_columns"] = missing_cols
    seen_l: set[str] = set()
    for raw in rows:
        m_l["total_received"] += 1
        res = validate_login_event_row(raw, known_customers, known_devices)
        if not res.valid or res.normalized is None:
            _record_rejection(m_l, r_l, res.reason_code or "INVALID")
            continue
        eid = res.normalized["event_id"]
        if eid in seen_l:
            m_l["duplicates"] += 1
            continue
        seen_l.add(eid)
        if _was_normalized(raw, res.normalized):
            m_l["normalized"] += 1
        else:
            m_l["valid_clean"] += 1
    datasets_report["login_events"] = _finalize_metrics(m_l, r_l)

    # 4. Transactions
    m_t = _init_dataset_metrics("transactions", "transactions.csv")
    r_t: Counter[str] = Counter()
    missing_cols, rows = _read_dataset_rows(target_dir / "transactions.csv", "transactions")
    m_t["missing_required_columns"] = missing_cols
    seen_t: set[str] = set()
    for raw in rows:
        m_t["total_received"] += 1
        res = validate_transaction_row(raw, known_customers, known_devices)
        if not res.valid or res.normalized is None:
            _record_rejection(m_t, r_t, res.reason_code or "INVALID")
            continue
        tid = res.normalized["transaction_id"]
        if tid in seen_t:
            m_t["duplicates"] += 1
            continue
        seen_t.add(tid)
        if _was_normalized(raw, res.normalized):
            m_t["normalized"] += 1
        else:
            m_t["valid_clean"] += 1
    datasets_report["transactions"] = _finalize_metrics(m_t, r_t)

    # 5. Reviewed Outcomes
    m_r = _init_dataset_metrics("reviewed_outcomes", "reviewed_outcomes.csv")
    r_r: Counter[str] = Counter()
    missing_cols, rows = _read_dataset_rows(target_dir / "reviewed_outcomes.csv", "reviewed_outcomes")
    m_r["missing_required_columns"] = missing_cols
    seen_r: set[str] = set()
    for raw in rows:
        m_r["total_received"] += 1
        res = validate_reviewed_outcome_row(raw, known_customers)
        if not res.valid or res.normalized is None:
            _record_rejection(m_r, r_r, res.reason_code or "INVALID")
            continue
        rid = res.normalized["review_id"]
        if rid in seen_r:
            m_r["duplicates"] += 1
            continue
        seen_r.add(rid)
        if _was_normalized(raw, res.normalized):
            m_r["normalized"] += 1
        else:
            m_r["valid_clean"] += 1
    datasets_report["reviewed_outcomes"] = _finalize_metrics(m_r, r_r)

    totals = {
        "total_received": sum(d["total_received"] for d in datasets_report.values()),
        "valid_clean": sum(d["valid_clean"] for d in datasets_report.values()),
        "normalized": sum(d["normalized"] for d in datasets_report.values()),
        "rejected_quarantined": sum(d["rejected_quarantined"] for d in datasets_report.values()),
        "duplicates": sum(d["duplicates"] for d in datasets_report.values()),
        "missing_identifier_count": sum(d["missing_identifier_count"] for d in datasets_report.values()),
        "invalid_timestamp_count": sum(d["invalid_timestamp_count"] for d in datasets_report.values()),
        "invalid_relationship_count": sum(d["invalid_relationship_count"] for d in datasets_report.values()),
    }
    usable_total = totals["valid_clean"] + totals["normalized"]
    totals["overall_quality_score"] = (
        round(100.0 * usable_total / totals["total_received"], 2) if totals["total_received"] else 0.0
    )

    return {
        "report_name": "RiskRadar Raw Dataset Quality Report",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_dir": str(target_dir),
        "quality_score_formula": QUALITY_SCORE_FORMULA,
        "summary": totals,
        "datasets": datasets_report,
    }
