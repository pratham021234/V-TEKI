"""Challenge tests: failure handling for malformed CSV, missing files, and insufficient anomaly data."""

from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.exceptions import IngestionError
from app.models.ingestion import IngestionRun
from app.services.anomaly_service import compare_rules_and_anomaly
from app.services.ingestion_service import run_ingestion


def test_malformed_csv_headers_fails_ingestion_cleanly(db_session, tmp_path: Path):
    bad_dir = tmp_path / "bad_raw"
    bad_dir.mkdir()
    (bad_dir / "customers.csv").write_text("customer_id,wrong_col\nC1,foo\n", encoding="utf-8")
    with pytest.raises(IngestionError) as exc_info:
        run_ingestion(db_session, source_dir=bad_dir, export_artifacts=False)
    assert exc_info.value.error_code == "malformed_csv_headers"

    run = db_session.execute(select(IngestionRun)).scalar_one()
    assert run.status == "failed"
    assert "missing required columns" in (run.error_message or "").lower()


def test_missing_source_file_fails_cleanly(db_session, tmp_path: Path):
    empty_dir = tmp_path / "empty_raw"
    empty_dir.mkdir()
    with pytest.raises(IngestionError) as exc_info:
        run_ingestion(db_session, source_dir=empty_dir, export_artifacts=False)
    assert exc_info.value.error_code == "missing_source_file"


def test_compare_returns_unavailable_when_population_empty(db_session):
    res = compare_rules_and_anomaly(db_session, as_of="2026-10-31T23:59:59Z")
    assert res["status"] == "unavailable"
    assert res["actual_samples"] == 0
