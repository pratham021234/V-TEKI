"""Tests for CSV metadata discovery engine and malformed-file handling."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DataSource, SourceColumn
from app.services.metadata_discovery import (
    DiscoveryError,
    discover_and_persist_columns,
    load_and_validate_csv,
)


def _create_source(db_session: Session, source_id: str, file_path: str) -> DataSource:
    source = DataSource(
        source_id=source_id,
        source_name=f"Source {source_id}",
        source_type="CSV",
        file_path=file_path,
        access_level="internal",
        scan_status="PENDING",
    )
    db_session.add(source)
    db_session.commit()
    return source


def test_discover_all_columns_and_exact_counts(db_session: Session) -> None:
    """Discovery identifies every column and accurate row/null/distinct counts."""
    source = _create_source(db_session, "SRC-DISC-1", "data/customers.csv")
    discovery, column_records = discover_and_persist_columns(
        db_session,
        source_id=source.source_id,
        file_path=source.file_path,
    )
    db_session.commit()

    assert discovery.row_count == 100
    assert discovery.column_count == 7
    assert [col.column_name for col in discovery.columns] == [
        "customer_id",
        "customer_name",
        "email_address",
        "phone_number",
        "city",
        "registration_date",
        "field_01",
    ]
    assert set(column_records.keys()) == {col.column_name for col in discovery.columns}

    email_meta = next(c for c in discovery.columns if c.column_name == "email_address")
    assert email_meta.total_rows == 100
    assert email_meta.null_count == 4
    assert email_meta.non_null_count == 96
    assert email_meta.distinct_count == 92
    assert email_meta.duplicate_count == 4
    assert email_meta.completeness_percentage == 96.0


def test_repeat_discovery_does_not_duplicate_source_columns(db_session: Session) -> None:
    """Running discovery twice reuses SourceColumn rows without creating duplicates."""
    source = _create_source(db_session, "SRC-DISC-2", "data/orders.csv")

    _, first_cols = discover_and_persist_columns(
        db_session, source_id=source.source_id, file_path=source.file_path
    )
    db_session.commit()
    first_ids = {name: col.column_id for name, col in first_cols.items()}

    _, second_cols = discover_and_persist_columns(
        db_session, source_id=source.source_id, file_path=source.file_path
    )
    db_session.commit()
    second_ids = {name: col.column_id for name, col in second_cols.items()}

    persisted = db_session.scalars(
        select(SourceColumn).where(SourceColumn.source_id == source.source_id)
    ).all()
    assert len(persisted) == 7
    assert first_ids == second_ids


def test_malformed_empty_encoding_and_duplicate_column_csvs_rejected(tmp_path: Path) -> None:
    """Discovery rejects empty, invalid UTF-8, duplicate-header, and ragged CSVs."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    empty_csv = data_dir / "empty.csv"
    empty_csv.write_text("", encoding="utf-8")
    with pytest.raises(DiscoveryError) as empty_exc:
        load_and_validate_csv(empty_csv, allowed_dir=data_dir)
    assert empty_exc.value.error_category == "EMPTY_FILE"

    dup_csv = data_dir / "dup.csv"
    dup_csv.write_text("id,email,email\n1,a@example.test,b@example.test\n", encoding="utf-8")
    with pytest.raises(DiscoveryError) as dup_exc:
        load_and_validate_csv(dup_csv, allowed_dir=data_dir)
    assert dup_exc.value.error_category == "DUPLICATE_COLUMNS"

    ragged_csv = data_dir / "ragged.csv"
    ragged_csv.write_text("a,b\n1,2\n3,4,5\n", encoding="utf-8")
    with pytest.raises(DiscoveryError) as ragged_exc:
        load_and_validate_csv(ragged_csv, allowed_dir=data_dir)
    assert ragged_exc.value.error_category == "MALFORMED_CSV"

    bad_encoding = data_dir / "encoding.csv"
    bad_encoding.write_bytes(b"id,name\n1,\xff\xfe\n")
    with pytest.raises(DiscoveryError) as enc_exc:
        load_and_validate_csv(bad_encoding, allowed_dir=data_dir)
    assert enc_exc.value.error_category == "ENCODING_ERROR"

    blank_header = data_dir / "blank_header.csv"
    blank_header.write_text("id,,name\n1,x,y\n", encoding="utf-8")
    with pytest.raises(DiscoveryError) as blank_exc:
        load_and_validate_csv(blank_header, allowed_dir=data_dir)
    assert blank_exc.value.error_category == "MALFORMED_CSV"
