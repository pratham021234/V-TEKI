"""Challenge tests: duplicate events and idempotent repeated ingestion."""

from sqlalchemy import func, select

from app.models.ingestion import QuarantineRecord
from app.models.login_event import LoginEvent
from app.models.transaction import Transaction
from app.services.ingestion_service import run_ingestion


def test_repeated_ingestion_does_not_double_count(db_session, sample_raw_dir):
    first = run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    assert first["status"] == "completed"
    assert first["total_inserted"] > 0
    assert first["duplicates_skipped"] >= 80

    c_logins_1 = db_session.scalar(select(func.count()).select_from(LoginEvent))
    c_txns_1 = db_session.scalar(select(func.count()).select_from(Transaction))
    c_quar_1 = db_session.scalar(select(func.count()).select_from(QuarantineRecord))

    second = run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    assert second["status"] == "completed"
    assert second["total_inserted"] == 0
    assert second["quarantined_new"] == 0

    c_logins_2 = db_session.scalar(select(func.count()).select_from(LoginEvent))
    c_txns_2 = db_session.scalar(select(func.count()).select_from(Transaction))
    c_quar_2 = db_session.scalar(select(func.count()).select_from(QuarantineRecord))

    assert c_logins_1 == c_logins_2
    assert c_txns_1 == c_txns_2
    assert c_quar_1 == c_quar_2
