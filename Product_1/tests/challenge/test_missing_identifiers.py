"""Challenge tests: missing and unknown identifiers are quarantined with traceable reasons."""

from sqlalchemy import select

from app.models.ingestion import QuarantineRecord
from app.services.ingestion_service import run_ingestion


def test_missing_and_unknown_identifiers_quarantined(db_session, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    reasons = set(db_session.execute(select(QuarantineRecord.reason_code)).scalars().all())
    assert "MISSING_CUSTOMER_ID" in reasons
    assert "UNKNOWN_CUSTOMER_REFERENCE" in reasons
    assert "UNKNOWN_DEVICE_REFERENCE" in reasons
    assert "MISSING_DEVICE_ID" in reasons
    assert "INVALID_TIMESTAMP" in reasons
    assert "NEGATIVE_OR_ZERO_AMOUNT" in reasons
