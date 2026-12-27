"""Generate Prompt 04 feature engineering, temporal leakage, and performance evidence artifacts.

Outputs:
  - evidence/feature-generation.json
  - evidence/feature-sample.json
  - evidence/temporal-leakage-check.json
  - evidence/feature-performance.json
"""

from __future__ import annotations

import json
import sys
import tempfile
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
from app.models.risk_snapshot import FeatureSnapshot
from app.models.transaction import Transaction
from app.services.feature_service import (
    generate_and_persist_features,
    generate_features_batch_with_metrics,
)

EVIDENCE_DIR = BASE_DIR / "evidence"
AS_OF = "2026-10-31T23:59:59Z"


def main() -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    db_file = BASE_DIR / "data" / "riskradar.db"
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    with Session(eng) as db:
        # Force fresh timed batch pass to measure real computation latency
        perf_metrics = generate_features_batch_with_metrics(db, as_of=AS_OF, force_recompute=True)
        # Immediate repeat proves snapshot idempotency
        repeat_metrics = generate_features_batch_with_metrics(db, as_of=AS_OF, force_recompute=False)
        total_snaps = db.scalar(select(func.count()).select_from(FeatureSnapshot)) or 0

        samples = {}
        for cid in ["CUST-1001", "CUST-1059", "CUST-1079", "CUST-1094"]:
            _, p = generate_and_persist_features(db, customer_id=cid, as_of=AS_OF)
            samples[cid] = {
                "as_of": p["as_of"],
                "feature_version": p["feature_version"],
                "observation_status": p["observation_status"],
                "missing_data_flags": p["missing_data_flags"],
                "features": p["features"],
                "windows": p["evidence"].get("windows", {}),
            }
    eng.dispose()

    # Dedicated isolated temporal leakage proof (never touches live DB)
    with tempfile.TemporaryDirectory() as td:
        tmp_eng = create_db_engine(f"sqlite:///{(Path(td) / 'leak.db').as_posix()}")
        init_database(target_engine=tmp_eng, seed_users=False)
        with Session(tmp_eng) as s:
            s.add(Customer(
                customer_id="CUST-TL", full_name="Temporal Check", email="tl@example.test", phone="+621",
                account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
                country="ID", created_at="2026-09-01T00:00:00Z",
            ))
            s.add(Customer(
                customer_id="CUST-TP", full_name="Peer Check", email="tp@example.test", phone="+622",
                account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
                country="ID", created_at="2026-09-01T00:00:00Z",
            ))
            s.add(Device(
                device_id="DEV-TL", customer_id="CUST-TL", device_fingerprint="FP-TL",
                device_type="Android", first_seen_at="2026-10-10T00:00:00Z", last_seen_at="2026-10-30T00:00:00Z", is_emulator=False,
            ))
            s.add(LoginEvent(
                event_id="L-BEFORE", customer_id="CUST-TL", device_id="DEV-TL", event_type="login",
                event_timestamp="2026-10-15T11:00:00Z", login_status="failed", ip_address="10.0.0.1", location="Jakarta",
            ))
            s.add(Transaction(
                transaction_id="T-BEFORE", customer_id="CUST-TL", device_id="DEV-TL",
                transaction_timestamp="2026-10-15T11:30:00Z", transaction_type="top_up", amount=150000,
                currency="IDR", status="successful", merchant_id="MER-1",
            ))
            s.commit()

            _, before = generate_and_persist_features(s, customer_id="CUST-TL", as_of="2026-10-15T12:00:00Z")

            # Inject boundary + future events + future shared device + future confirmed_fraud review
            s.add(Device(
                device_id="DEV-TP", customer_id="CUST-TP", device_fingerprint="FP-TL",
                device_type="iOS", first_seen_at="2026-10-20T00:00:00Z", last_seen_at="2026-10-25T00:00:00Z", is_emulator=False,
            ))
            s.add(LoginEvent(
                event_id="L-EXACT", customer_id="CUST-TL", device_id="DEV-TL", event_type="login",
                event_timestamp="2026-10-15T12:00:00Z", login_status="failed", ip_address="10.0.0.1", location="Jakarta",
            ))
            s.add(Transaction(
                transaction_id="T-FUTURE", customer_id="CUST-TL", device_id="DEV-TL",
                transaction_timestamp="2026-10-16T10:00:00Z", transaction_type="top_up", amount=950000,
                currency="IDR", status="successful", merchant_id="MER-1",
            ))
            s.add(ReviewedOutcome(
                review_id="REV-FUTURE", customer_id="CUST-TL", outcome="confirmed_fraud",
                reviewed_at="2026-11-05T10:00:00Z", reviewer_id="ANALYST-001", review_notes="post-period",
            ))
            s.commit()

            _, after = generate_and_persist_features(
                s, customer_id="CUST-TL", as_of="2026-10-15T12:00:00Z", force_recompute=True
            )
            leakage_passed = before["features"] == after["features"]
        tmp_eng.dispose()

    (EVIDENCE_DIR / "feature-generation.json").write_text(
        json.dumps(
            {
                "initial_generation": perf_metrics,
                "idempotent_repeat": repeat_metrics,
                "total_feature_snapshots_in_db": total_snaps,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "feature-sample.json").write_text(json.dumps(samples, indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "temporal-leakage-check.json").write_text(
        json.dumps(
            {
                "as_of": "2026-10-15T12:00:00Z",
                "injected_future_items": [
                    "device shared by CUST-TP at 2026-10-20T00:00:00Z",
                    "failed login exactly at cutoff 2026-10-15T12:00:00Z",
                    "top_up 950000 IDR at 2026-10-16T10:00:00Z",
                    "reviewed_outcome confirmed_fraud at 2026-11-05T10:00:00Z",
                ],
                "features_before": before["features"],
                "features_after_recompute": after["features"],
                "identical": leakage_passed,
                "result": "PASS" if leakage_passed else "FAIL",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "feature-performance.json").write_text(
        json.dumps(
            {
                "customers_processed": perf_metrics["customers_processed"],
                "feature_version": perf_metrics["feature_version"],
                "as_of": perf_metrics["as_of"],
                "full_compute_elapsed_ms": perf_metrics["elapsed_ms"],
                "idempotent_reuse_elapsed_ms": repeat_metrics["elapsed_ms"],
                "total_snapshots_persisted": total_snaps,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("PERF:", json.dumps(perf_metrics))
    print("REPEAT:", json.dumps(repeat_metrics))
    print("LEAKAGE_PASS:", leakage_passed)


if __name__ == "__main__":
    main()
