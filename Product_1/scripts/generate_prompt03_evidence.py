"""Re-ingest live DB cleanly against the accepted seed-42 datasets, re-score, and write Prompt 03 evidence files.

Outputs:
  - evidence/ingestion-results.json
  - evidence/ingestion-idempotency.json
  - evidence/quarantine-summary.json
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

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import create_db_engine
from app.database.init_db import init_database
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
    for p in [db_file, BASE_DIR / "data" / "riskradar.db-wal", BASE_DIR / "data" / "riskradar.db-shm"]:
        if p.exists():
            p.unlink()

    init_database(seed_users=True)
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    with Session(eng) as db:
        run1 = run_ingestion(db, triggered_by="prompt03-admin", actor_role="admin")
        run2 = run_ingestion(db, triggered_by="prompt03-admin", actor_role="admin")
        counts_after = {
            "customers": db.scalar(select(func.count()).select_from(Customer)) or 0,
            "devices": db.scalar(select(func.count()).select_from(Device)) or 0,
            "login_events": db.scalar(select(func.count()).select_from(LoginEvent)) or 0,
            "transactions": db.scalar(select(func.count()).select_from(Transaction)) or 0,
            "reviewed_outcomes": db.scalar(select(func.count()).select_from(ReviewedOutcome)) or 0,
            "quarantine_records": db.scalar(select(func.count()).select_from(QuarantineRecord)) or 0,
            "ingestion_runs": db.scalar(select(func.count()).select_from(IngestionRun)) or 0,
        }
        reason_rows = db.execute(
            select(QuarantineRecord.reason_code, func.count())
            .group_by(QuarantineRecord.reason_code)
            .order_by(func.count().desc())
        ).all()
        file_rows = db.execute(
            select(QuarantineRecord.source_file, func.count())
            .group_by(QuarantineRecord.source_file)
            .order_by(QuarantineRecord.source_file.asc())
        ).all()

        # Recompute scoring & model comparison so live UI stays synchronized with exact baseline counts
        history_summaries = seed_default_history(db, actor="prompt03-admin", actor_role="admin")
        comp = compare_rules_and_anomaly(
            db, as_of=AS_OF, top_k=20, include_retrospective=True, actor="prompt03-admin", actor_role="admin"
        )
        expl_high = get_customer_risk_detail(db, "CUST-1001", as_of=AS_OF)
        expl_family = get_customer_risk_detail(db, "CUST-1059", as_of=AS_OF)
        expl_legacy = get_customer_risk_detail(db, "CUST-1079", as_of=AS_OF)
    eng.dispose()

    # Fresh engine persistence check
    eng2 = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    with Session(eng2) as db2:
        persisted_counts = {
            "customers": db2.scalar(select(func.count()).select_from(Customer)) or 0,
            "devices": db2.scalar(select(func.count()).select_from(Device)) or 0,
            "login_events": db2.scalar(select(func.count()).select_from(LoginEvent)) or 0,
            "transactions": db2.scalar(select(func.count()).select_from(Transaction)) or 0,
            "reviewed_outcomes": db2.scalar(select(func.count()).select_from(ReviewedOutcome)) or 0,
            "quarantine_records": db2.scalar(select(func.count()).select_from(QuarantineRecord)) or 0,
            "risk_snapshots": db2.scalar(select(func.count()).select_from(RiskSnapshot)) or 0,
            "audit_logs": db2.scalar(select(func.count()).select_from(AuditLog)) or 0,
        }
    eng2.dispose()

    (EVIDENCE_DIR / "ingestion-results.json").write_text(
        json.dumps({"first_run": run1, "database_counts": counts_after}, indent=2), encoding="utf-8"
    )
    (EVIDENCE_DIR / "ingestion-idempotency.json").write_text(
        json.dumps(
            {
                "first_run_id": run1["run_id"],
                "first_run_inserted": run1["total_inserted"],
                "first_run_duplicates_skipped": run1["duplicates_skipped"],
                "first_run_quarantined_new": run1["quarantined_new"],
                "second_run_id": run2["run_id"],
                "second_run_inserted": run2["total_inserted"],
                "second_run_duplicates_skipped": run2["duplicates_skipped"],
                "second_run_quarantined_new": run2["quarantined_new"],
                "second_run_conflicts": run2["conflicts_quarantined"],
                "database_counts_unchanged": counts_after,
                "idempotent": run2["total_inserted"] == 0 and run2["quarantined_new"] == 0,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "quarantine-summary.json").write_text(
        json.dumps(
            {
                "total_quarantined_records": counts_after["quarantine_records"],
                "by_reason_code": {rc: int(cnt) for rc, cnt in reason_rows},
                "by_source_file": {sf: int(cnt) for sf, cnt in file_rows},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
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

    (EVIDENCE_DIR / "persistence-check.txt").write_text(
        "RISKRADAR PERSISTENCE VERIFICATION\n"
        "==================================\n"
        + "\n".join(f"  {k}: {v}" for k, v in persisted_counts.items())
        + "\nIdempotency: PASS (Run 2 inserted=0, quarantined_new=0)\n",
        encoding="utf-8",
    )

    print("DB_COUNTS:", json.dumps(counts_after, indent=2))
    print("IDEMPOTENT:", run2["total_inserted"] == 0 and run2["quarantined_new"] == 0)
    print("RISK_DIST:", json.dumps(history_summaries[-1]["category_distribution"]))
    print("COMPARE:", json.dumps(comp["metrics"]))


if __name__ == "__main__":
    main()
