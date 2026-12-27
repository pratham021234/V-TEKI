"""Integration tests for full CSV ingestion pipeline."""

from app.services.ingestion_service import run_ingestion


def test_full_ingestion_pipeline_counts_and_normalization(db_session, sample_raw_dir):
    summary = run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    assert summary["status"] == "completed"
    assert summary["customers_inserted"] == 300
    assert summary["reviewed_outcomes_inserted"] == 40
    assert summary["duplicates_skipped"] == 85
    assert summary["quarantined_records"] >= 100
    assert summary["quarantined_new"] == summary["quarantined_records"]
    assert "MISSING_CUSTOMER_ID" in summary["quarantine_reason_counts"]
    assert "PRE_PERIOD_REVIEW_DATE" in summary["quarantine_reason_counts"]
