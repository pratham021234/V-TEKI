"""Generate Prompt 05 risk scoring, rule validation, queue, temporal, and performance evidence artifacts.

Outputs:
  - evidence/risk-scoring-summary.json
  - evidence/risk-score-samples.json
  - evidence/risk-rule-validation.json
  - evidence/risk-queue-summary.json
  - evidence/risk-temporal-check.json
  - evidence/risk-performance.json
"""

from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import create_db_engine
from app.database.init_db import init_database
from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import RiskSnapshot
from app.models.transaction import Transaction
from app.services.risk_engine import (
    evaluate_rules,
    get_customer_risk_detail,
    score_batch,
    score_customer,
)

EVIDENCE_DIR = BASE_DIR / "evidence"
AS_OF = "2026-10-31T23:59:59Z"


def main() -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    db_file = BASE_DIR / "data" / "riskradar.db"
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    with Session(eng) as db:
        # Refresh clean Prompt 05 scores under new revision only if existing R05 differed
        batch_first = score_batch(db, as_of=AS_OF, method_version="risk-rules-v1.0-p05", force_recompute=False, actor="prompt05-evidence", actor_role="admin")
        batch_repeat = score_batch(db, as_of=AS_OF, method_version="risk-rules-v1.0-p05", force_recompute=False, actor="prompt05-evidence", actor_role="admin")

        snaps = db.execute(
            select(RiskSnapshot).where(
                RiskSnapshot.as_of == AS_OF,
                RiskSnapshot.method_version == "risk-rules-v1.0-p05",
            )
        ).scalars().all()

        rule_counter: Counter[str] = Counter()
        for s in snaps:
            for r in s.reasons:
                rule_counter[r.reason_code] += 1

        samples = {}
        for cid in ["CUST-1001", "CUST-1019", "CUST-1049", "CUST-1059", "CUST-1079", "CUST-1094"]:
            detail = get_customer_risk_detail(db, cid, as_of=AS_OF)
            samples[cid] = detail["current"]

        # Queue summary
        ordered = sorted(
            snaps,
            key=lambda s: ({"critical": 0, "high": 1, "medium": 2, "low": 3}.get(s.category, 9), -s.score, s.customer_id),
        )
        queue_summary = {
            "as_of": AS_OF,
            "method_version": "risk-rules-v1.0-p05",
            "total_customers": len(ordered),
            "top_10": [
                {
                    "rank": idx + 1,
                    "customer_id": s.customer_id,
                    "score": int(s.score),
                    "band": s.category,
                    "observation_status": s.observation_status,
                    "reason_codes": [r.reason_code for r in s.reasons],
                }
                for idx, s in enumerate(ordered[:10])
            ],
        }
        total_risk_snaps = db.scalar(select(func.count()).select_from(RiskSnapshot)) or 0
    eng.dispose()

    # Exact rule threshold validation table
    base = {"failed_logins_24h": 0, "topups_1h": 0, "new_device_failed_login_high_value_seq": False, "topup_amount_24h": 0.0, "rapid_transactions_10m": 0, "shared_device_accounts": 0}
    rule_checks = {
        "R01_at_threshold": evaluate_rules({**base, "failed_logins_24h": 5})["score"] == 20,
        "R01_below_threshold": evaluate_rules({**base, "failed_logins_24h": 4})["score"] == 0,
        "R02_at_threshold": evaluate_rules({**base, "topups_1h": 3})["score"] == 15,
        "R02_below_threshold": evaluate_rules({**base, "topups_1h": 2})["score"] == 0,
        "R03_triggered": evaluate_rules({**base, "new_device_failed_login_high_value_seq": True})["score"] == 25,
        "R04_at_threshold": evaluate_rules({**base, "topup_amount_24h": 1_000_000.0})["score"] == 15,
        "R04_below_threshold": evaluate_rules({**base, "topup_amount_24h": 999_999.99})["score"] == 0,
        "R05_at_threshold": evaluate_rules({**base, "rapid_transactions_10m": 3})["score"] == 15,
        "R05_below_threshold": evaluate_rules({**base, "rapid_transactions_10m": 2})["score"] == 0,
        "R06_alone_zero": evaluate_rules({**base, "shared_device_accounts": 3})["score"] == 0,
        "R06_with_R01": evaluate_rules({**base, "failed_logins_24h": 5, "shared_device_accounts": 2})["score"] == 30,
        "cap_at_100": evaluate_rules({"failed_logins_24h": 9, "topups_1h": 5, "new_device_failed_login_high_value_seq": True, "topup_amount_24h": 3_000_000.0, "rapid_transactions_10m": 5, "shared_device_accounts": 3})["score"] == 100,
        "missing_features_zero": evaluate_rules({})["score"] == 0,
    }

    # DB-backed temporal leakage proof
    with tempfile.TemporaryDirectory() as td:
        tmp_eng = create_db_engine(f"sqlite:///{(Path(td) / 'risk_tl.db').as_posix()}")
        init_database(target_engine=tmp_eng, seed_users=False)
        with Session(tmp_eng) as s:
            s.add(Customer(
                customer_id="CUST-RTL", full_name="Risk Temporal", email="rtl@example.test", phone="+621",
                account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=True,
                country="ID", created_at="2026-09-01T00:00:00Z",
            ))
            s.add(Device(
                device_id="DEV-RTL", customer_id="CUST-RTL", device_fingerprint="FP-RTL",
                device_type="Android", first_seen_at="2026-10-01T00:00:00Z", last_seen_at="2026-10-30T00:00:00Z", is_emulator=False,
            ))
            s.add(LoginEvent(
                event_id="L-RTL-PRE", customer_id="CUST-RTL", device_id="DEV-RTL", event_type="login",
                event_timestamp="2026-10-15T11:00:00Z", login_status="success", ip_address="10.0.0.1", location="Jakarta",
            ))
            s.commit()

            before = score_customer(s, customer_id="CUST-RTL", as_of="2026-10-15T12:00:00Z")
            for i in range(6):
                s.add(LoginEvent(
                    event_id=f"L-RTL-FUT-{i}", customer_id="CUST-RTL", device_id="DEV-RTL", event_type="login",
                    event_timestamp=f"2026-10-16T10:0{i}:00Z", login_status="failed", ip_address="10.0.0.9", location="Jakarta",
                ))
            s.add(Transaction(
                transaction_id="T-RTL-FUT", customer_id="CUST-RTL", device_id="DEV-RTL",
                transaction_timestamp="2026-10-16T10:20:00Z", transaction_type="top_up", amount=Decimal("1500000.00"),
                currency="IDR", status="successful", merchant_id="MER-1",
            ))
            s.add(ReviewedOutcome(
                review_id="REV-RTL", customer_id="CUST-RTL", outcome="confirmed_fraud",
                reviewed_at="2026-11-10T10:00:00Z", reviewer_id="ANALYST-001", review_notes="post-period",
            ))
            s.commit()
            after = score_customer(s, customer_id="CUST-RTL", as_of="2026-10-15T12:00:00Z", force_recompute=True)
            temporal_pass = before["score"] == after["score"] == 0
        tmp_eng.dispose()

    (EVIDENCE_DIR / "risk-scoring-summary.json").write_text(
        json.dumps(
            {
                "batch_first_run": batch_first,
                "batch_idempotent_repeat": batch_repeat,
                "triggered_reason_distribution": dict(rule_counter.most_common()),
                "total_risk_snapshots_in_db": total_risk_snaps,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "risk-score-samples.json").write_text(json.dumps(samples, indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "risk-rule-validation.json").write_text(
        json.dumps({"all_passed": all(rule_checks.values()), "checks": rule_checks}, indent=2),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "risk-queue-summary.json").write_text(json.dumps(queue_summary, indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "risk-temporal-check.json").write_text(
        json.dumps(
            {
                "as_of": "2026-10-15T12:00:00Z",
                "score_before_future_events": before["score"],
                "score_after_future_events_recompute": after["score"],
                "result": "PASS" if temporal_pass else "FAIL",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "risk-performance.json").write_text(
        json.dumps(
            {
                "customers_scored": batch_first["customers_scored"],
                "first_run_elapsed_ms": batch_first["elapsed_ms"],
                "idempotent_reuse_elapsed_ms": batch_repeat["elapsed_ms"],
                "method_version": batch_first["method_version"],
                "feature_version": batch_first["feature_version"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("BATCH_FIRST:", json.dumps(batch_first))
    print("BATCH_REPEAT:", json.dumps(batch_repeat))
    print("ALL_RULE_CHECKS:", all(rule_checks.values()))
    print("TEMPORAL_PASS:", temporal_pass)
    print("RULES_DIST:", dict(rule_counter.most_common()))


if __name__ == "__main__":
    main()
