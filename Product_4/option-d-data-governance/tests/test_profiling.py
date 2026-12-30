"""Tests for privacy-safe aggregate column profiling."""

from __future__ import annotations

import json

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ColumnProfile, DataSource
from app.services.metadata_discovery import discover_and_persist_columns
from app.services.profiler import (
    classify_value_shape,
    compute_column_profile_context,
    profile_and_persist_dataframe,
)


def test_profile_statistics_and_persistence(db_session: Session) -> None:
    """Profiling computes accurate stats and persists ColumnProfile rows safely."""
    source = DataSource(
        source_id="SRC-PROF-1",
        source_name="Customer CRM",
        source_type="CSV",
        file_path="data/customers.csv",
        access_level="all_staff",
        scan_status="PENDING",
    )
    db_session.add(source)
    db_session.commit()

    from app.models import ScanRun

    scan = ScanRun(
        scan_id="SCAN-PROF-1",
        source_id=source.source_id,
        scan_version=1,
        status="RUNNING",
    )
    db_session.add(scan)
    db_session.commit()

    discovery, col_records = discover_and_persist_columns(
        db_session, source_id=source.source_id, file_path=source.file_path
    )
    contexts = profile_and_persist_dataframe(
        db_session,
        source_id=source.source_id,
        scan_id=scan.scan_id,
        source_fingerprint="a" * 64,
        dataframe=discovery.dataframe,
        column_records=col_records,
    )
    db_session.commit()

    assert len(contexts) == 7
    email_ctx = next(c for c in contexts if c.column_name == "email_address")
    assert email_ctx.total_rows == 100
    assert email_ctx.null_count == 4
    assert email_ctx.non_null_count == 96
    assert email_ctx.null_percentage == 4.0
    assert email_ctx.completeness_percentage == 96.0
    assert email_ctx.distinct_count == 92
    assert email_ctx.duplicate_count == 4
    assert email_ctx.duplicate_percentage == round((4 / 96) * 100.0, 2)
    assert email_ctx.format_distribution["email_like_shape"] == 96
    assert email_ctx.format_distribution["empty_or_null"] == 4

    persisted = db_session.scalars(
        select(ColumnProfile).where(ColumnProfile.scan_id == scan.scan_id)
    ).all()
    assert len(persisted) == 7

    # Ensure zero raw email strings exist anywhere in persisted profile records.
    raw_emails = [val for val in discovery.dataframe["email_address"].tolist() if val]
    serialized_profiles = json.dumps(
        [
            {
                "data_type": p.data_type,
                "format_distribution": p.format_distribution,
            }
            for p in persisted
        ]
    )
    for sample_email in raw_emails:
        assert sample_email not in serialized_profiles


def test_format_shape_classification_is_abstract_and_safe() -> None:
    """Value shape classifier emits abstract categories only, never raw inputs."""
    assert classify_value_shape("alex.morgan.1@example.test") == "email_like_shape"
    assert classify_value_shape("+1-202-555-0101") == "phone_like_shape"
    assert classify_value_shape("2026120000001001") == "digits_16"
    assert classify_value_shape("9900202601010001") == "digits_16"
    assert classify_value_shape("CUST-1001") == "code_or_id_shape"
    assert classify_value_shape("2026-05-01") == "date_shape"
    assert classify_value_shape("2026-12-01T08:17:00Z") == "iso_datetime_shape"
    assert classify_value_shape('{"service": "auth"}') == "json_object_shape"
    assert classify_value_shape("Sent to user@logs.example.test now.") == "text_with_email_shape"
    assert classify_value_shape("") == "empty_or_null"


def test_profile_handles_header_only_empty_dataframe() -> None:
    """Profiling an empty (0-row) column avoids division-by-zero cleanly."""
    ctx = compute_column_profile_context(
        source_id="SRC-EMPTY",
        scan_id="SCAN-EMPTY",
        source_fingerprint="0" * 64,
        column_name="email_address",
        series=pd.Series([], dtype=str),
    )
    assert ctx.total_rows == 0
    assert ctx.null_count == 0
    assert ctx.non_null_count == 0
    assert ctx.null_percentage == 0.0
    assert ctx.completeness_percentage == 0.0
    assert ctx.duplicate_percentage == 0.0
    assert ctx.inferred_data_type == "empty"
    assert ctx.length_stats == {"min": None, "max": None}
