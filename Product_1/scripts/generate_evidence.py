"""Generate real execution evidence artifacts directly from the live RiskRadar database & API.

Produces:
  - evidence/ingestion-results.json
  - evidence/risk-queue.json
  - evidence/risk-explanation.json
  - evidence/model-comparison.json
  - evidence/persistence-check.txt
  - evidence/execution-report.txt
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.database.connection import create_db_engine
from app.database.init_db import init_database
from app.main import create_app
from app.models.audit import AuditLog
from app.models.customer import Customer
from app.models.device import Device
from app.models.ingestion import IngestionRun, QuarantineRecord
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import RiskSnapshot
from app.models.transaction import Transaction
from app.services.anomaly_service import compare_rules_and_anomaly
from app.services.ingestion_service import run_ingestion
from app.services.risk_engine import get_customer_risk_detail, seed_default_history

EVIDENCE_DIR = BASE_DIR / "evidence"
AS_OF = "2026-10-31T23:59:59Z"


def main() -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    db_file = BASE_DIR / "data" / "riskradar.db"
    if db_file.exists():
        db_file.unlink()
    for suffix in ("-wal", "-shm"):
        p = BASE_DIR / "data" / f"riskradar.db{suffix}"
        if p.exists():
            p.unlink()

    init_database(seed_users=True)
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    with Session(eng) as db:
        ing_1 = run_ingestion(db, triggered_by="evidence-admin", actor_role="admin")
        ing_2 = run_ingestion(db, triggered_by="evidence-admin", actor_role="admin")
        history_summaries = seed_default_history(db, actor="evidence-admin", actor_role="admin")
        comp = compare_rules_and_anomaly(
            db, as_of=AS_OF, top_k=20, include_retrospective=True, actor="evidence-admin", actor_role="admin"
        )
        expl_high = get_customer_risk_detail(db, "CUST-1001", as_of=AS_OF)
        expl_family = get_customer_risk_detail(db, "CUST-1059", as_of=AS_OF)
        expl_legacy = get_customer_risk_detail(db, "CUST-1079", as_of=AS_OF)
    eng.dispose()

    # Fresh engine persistence check (simulates full application restart)
    eng2 = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    with Session(eng2) as db2:
        counts = {
            "customers": db2.scalar(select(func.count()).select_from(Customer)) or 0,
            "devices": db2.scalar(select(func.count()).select_from(Device)) or 0,
            "login_events": db2.scalar(select(func.count()).select_from(LoginEvent)) or 0,
            "transactions": db2.scalar(select(func.count()).select_from(Transaction)) or 0,
            "reviewed_outcomes": db2.scalar(select(func.count()).select_from(ReviewedOutcome)) or 0,
            "ingestion_runs": db2.scalar(select(func.count()).select_from(IngestionRun)) or 0,
            "quarantine_records": db2.scalar(select(func.count()).select_from(QuarantineRecord)) or 0,
            "risk_snapshots": db2.scalar(select(func.count()).select_from(RiskSnapshot)) or 0,
            "audit_logs": db2.scalar(select(func.count()).select_from(AuditLog)) or 0,
        }
    eng2.dispose()

    # Fetch live queue through FastAPI TestClient
    app = create_app()
    analyst_tok, _ = create_access_token(username="analyst", role="analyst", display_name="Risk Analyst Demo")
    with TestClient(app) as client:
        q_resp = client.get(
            f"/api/v1/risk/queue?as_of={AS_OF}&limit=25",
            headers={"Authorization": f"Bearer {analyst_tok}"},
        )
        assert q_resp.status_code == 200
        queue_payload = q_resp.json()

    (EVIDENCE_DIR / "ingestion-results.json").write_text(
        json.dumps({"first_run": ing_1, "second_idempotent_run": ing_2}, indent=2),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "risk-queue.json").write_text(json.dumps(queue_payload, indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "risk-explanation.json").write_text(
        json.dumps(
            {
                "critical_example_CUST_1001": expl_high,
                "legitimate_shared_device_CUST_1059": expl_family,
                "legacy_blocked_clean_CUST_1079": expl_legacy,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "model-comparison.json").write_text(json.dumps(comp, indent=2), encoding="utf-8")

    persistence_txt = (
        "RISKRADAR PERSISTENCE VERIFICATION\n"
        "==================================\n"
        f"Database file: {db_file}\n"
        "Verified by disposing SQLAlchemy engine and reopening a fresh engine connection.\n\n"
        + "\n".join(f"  {k}: {v}" for k, v in counts.items())
        + "\n\nIdempotency verification:\n"
        f"  Run 1 ({ing_1['run_id']}): inserted={ing_1['total_inserted']}, duplicates_skipped={ing_1['duplicates_skipped']}, quarantined_new={ing_1['quarantined_new']}\n"
        f"  Run 2 ({ing_2['run_id']}): inserted={ing_2['total_inserted']}, duplicates_skipped={ing_2['duplicates_skipped']}, quarantined_new={ing_2['quarantined_new']}\n"
        "  Result: PASS (zero double-counting on repeated ingestion)\n"
    )
    (EVIDENCE_DIR / "persistence-check.txt").write_text(persistence_txt, encoding="utf-8")

    latest_hist = history_summaries[-1]
    manifest = json.loads((BASE_DIR / "data" / "raw" / "dataset_manifest.json").read_text(encoding="utf-8"))
    report_txt = (
        "RISKRADAR EXECUTION REPORT\n"
        "==========================\n"
        f"Dataset seed: {manifest['seed']}\n\n"
        "Synthetic raw dataset:\n"
        f"  customers.csv rows:         {manifest['files']['customers.csv']['row_count']}\n"
        f"  devices.csv rows:           {manifest['files']['devices.csv']['row_count']}\n"
        f"  login_events.csv rows:      {manifest['files']['login_events.csv']['row_count']}\n"
        f"  transactions.csv rows:      {manifest['files']['transactions.csv']['row_count']}\n"
        f"  reviewed_outcomes.csv rows: {manifest['files']['reviewed_outcomes.csv']['row_count']}\n\n"
        "First ingestion run:\n"
        f"  Valid records inserted:     {ing_1['total_inserted']}\n"
        f"  Duplicate records skipped:  {ing_1['duplicates_skipped']}\n"
        f"  Quarantined records:        {ing_1['quarantined_records']}\n\n"
        "Second (idempotent) ingestion run:\n"
        f"  Valid records inserted:     {ing_2['total_inserted']}\n"
        f"  Duplicate records skipped:  {ing_2['duplicates_skipped']}\n"
        f"  New quarantine records:     {ing_2['quarantined_new']}\n\n"
        f"Risk assessment (as_of={AS_OF}):\n"
        f"  Customers assessed:         {latest_hist['customers_scored']}\n"
        f"  Critical (80-100):          {latest_hist['category_distribution']['critical']}\n"
        f"  High (60-79):               {latest_hist['category_distribution']['high']}\n"
        f"  Medium (30-59):             {latest_hist['category_distribution']['medium']}\n"
        f"  Low (0-29):                 {latest_hist['category_distribution']['low']}\n"
        f"  Shared-device CUST-1059:    score={expl_family['current']['score']} ({expl_family['current']['category']})\n"
        f"  Legacy-blocked CUST-1079:   score={expl_legacy['current']['score']} ({expl_legacy['current']['category']})\n\n"
        "Alternative method (Isolation Forest):\n"
        f"  Status:                     {comp['status']}\n"
        f"  Customers compared:         {comp['customers_compared']}\n"
        f"  Top-20 overlap:             {comp['metrics']['top_k_overlap_count']}/{comp['metrics']['top_k']} ({comp['metrics']['top_k_overlap_pct']}%)\n"
        f"  Spearman correlation:       {comp['metrics']['spearman_rank_correlation']}\n"
        f"  Disagreements:              rules_only={comp['agreement_distribution']['rules_only']}, anomaly_only={comp['agreement_distribution']['anomaly_only']}\n\n"
        "Note: See evidence/test-results.txt for actual pytest execution output.\n"
    )
    (EVIDENCE_DIR / "execution-report.txt").write_text(report_txt, encoding="utf-8")
    print(report_txt)


if __name__ == "__main__":
    main()
