"""Integration tests for SQLite persistence across engine restart."""

from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import create_db_engine
from app.database.init_db import init_database
from app.models.audit import AuditLog
from app.models.customer import Customer
from app.models.investigation import Investigation, InvestigationHistory
from app.models.risk_snapshot import RiskSnapshot
from app.services.ingestion_service import run_ingestion
from app.services.investigation_service import create_investigation, update_investigation
from app.services.risk_engine import score_customer


def test_data_survives_engine_dispose_and_reopen(tmp_path: Path, sample_raw_dir: Path):
    db_file = tmp_path / "persist.db"
    url = f"sqlite:///{db_file.as_posix()}"

    eng1 = create_db_engine(url)
    init_database(target_engine=eng1, seed_users=True)
    with Session(eng1) as s1:
        run_ingestion(s1, source_dir=sample_raw_dir, export_artifacts=False)
        snap = score_customer(s1, customer_id="CUST-1001", as_of="2026-10-31T23:59:59Z")
        inv = create_investigation(
            s1,
            customer_id="CUST-1001",
            risk_snapshot_id=snap["snapshot_id"],
            analyst_id="analyst",
            actor_role="analyst",
            notes="Initial triage",
        )
        update_investigation(
            s1,
            investigation_id=inv["id"],
            analyst_id="analyst",
            actor_role="analyst",
            status="closed",
            outcome="confirmed_fraud",
            notes="Confirmed after evidence review.",
        )
        inv_id = inv["id"]
    eng1.dispose()

    # Reopen brand-new engine against same SQLite file
    eng2 = create_db_engine(url)
    with Session(eng2) as s2:
        assert s2.scalar(select(func.count()).select_from(Customer)) == 300
        assert s2.scalar(select(func.count()).select_from(RiskSnapshot)) == 1
        persisted_inv = s2.get(Investigation, inv_id)
        assert persisted_inv is not None
        assert persisted_inv.status == "closed"
        assert persisted_inv.outcome == "confirmed_fraud"
        hist_count = s2.scalar(select(func.count()).select_from(InvestigationHistory).where(InvestigationHistory.investigation_id == inv_id))
        assert hist_count == 2
        audit_count = s2.scalar(select(func.count()).select_from(AuditLog))
        assert audit_count >= 3
    eng2.dispose()
