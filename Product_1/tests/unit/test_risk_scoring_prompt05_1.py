"""Prompt 05.1 regression tests: queue default, invalid timestamp 422, duplicate batch IDs, N+1 query guard, and non-zero temporal proof."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import event, func, select

from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import RiskSnapshot
from app.models.transaction import Transaction
from app.services.ingestion_service import run_ingestion
from app.services.risk_engine import score_batch, score_customer


def test_queue_default_excludes_unassessed_and_invalid_timestamp_returns_422(
    client, db_session, admin_headers, analyst_headers, sample_raw_dir
):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    as_of = "2026-10-31T23:59:59Z"
    assert client.post("/api/v1/risk/score/batch", headers=admin_headers, json={"as_of": as_of}).status_code == 200

    # Default call (no include_unassessed param) MUST exclude the 12 unassessed customers
    q_default = client.get(f"/api/v1/risk/queue?as_of={as_of}&limit=300", headers=analyst_headers)
    assert q_default.status_code == 200
    assert q_default.json()["total"] == 288
    assert all(i["assessment_status"] != "unassessed" for i in q_default.json()["items"])

    # Invalid timestamps return clean 422, never 500
    bad_score = client.post(
        "/api/v1/risk/score",
        headers=admin_headers,
        json={"customer_id": "CUST-1001", "as_of": "not-a-valid-date"},
    )
    assert bad_score.status_code == 422
    assert bad_score.json()["error"]["code"] == "invalid_timestamp"

    bad_queue = client.get("/api/v1/risk/queue?as_of=not-a-valid-date", headers=analyst_headers)
    assert bad_queue.status_code == 422


def test_duplicate_customer_ids_in_batch_and_no_n_plus_one_selects(db_engine, db_session, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    as_of = "2026-10-31T23:59:59Z"

    # Duplicate customer IDs produce exactly 1 snapshot & count
    dup_res = score_batch(db_session, as_of=as_of, customer_ids=["CUST-1001", "CUST-1001"])
    assert dup_res["customers_scored"] == 1
    assert db_session.scalar(select(func.count()).select_from(RiskSnapshot)) == 1

    # Measure SELECT query count across 300-customer batch (must NOT scale as O(N) N+1 SELECTs)
    select_count = 0

    def _count_selects(_conn, _cursor, statement, _parameters, _context, _executemany):
        nonlocal select_count
        if statement.lstrip().upper().startswith("SELECT"):
            select_count += 1

    event.listen(db_engine, "before_cursor_execute", _count_selects)
    try:
        full_res = score_batch(db_session, as_of=as_of)
    finally:
        event.remove(db_engine, "before_cursor_execute", _count_selects)

    assert full_res["customers_scored"] == 300
    assert select_count < 25, f"Expected constant batch SELECTs (<25), got {select_count}"


def test_nonzero_historical_score_stable_while_later_cutoff_escalates(db_session):
    db_session.add(Customer(
        customer_id="CUST-NZ", full_name="NonZero Temporal", email="nz@example.test", phone="+621",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.add(Customer(
        customer_id="CUST-NZ-PEER", full_name="Peer", email="nzp@example.test", phone="+622",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.add(Device(
        device_id="DEV-NZ", customer_id="CUST-NZ", device_fingerprint="FP-NZ",
        device_type="Android", first_seen_at="2026-10-01T00:00:00Z", last_seen_at="2026-10-30T00:00:00Z", is_emulator=False,
    ))
    # 5 failed logins strictly before 2026-10-15T12:00:00Z -> triggers R01 (+20)
    for i in range(5):
        db_session.add(LoginEvent(
            event_id=f"L-NZ-PRE-{i}", customer_id="CUST-NZ", device_id="DEV-NZ", event_type="login",
            event_timestamp=f"2026-10-15T10:0{i}:00Z", login_status="failed", ip_address="10.0.0.1", location="Jakarta",
        ))
    db_session.commit()

    hist_as_of = "2026-10-15T12:00:00Z"
    initial = score_customer(db_session, customer_id="CUST-NZ", as_of=hist_as_of)
    assert initial["score"] == 20
    assert initial["triggered_rule_ids"] == ["R01"]

    # Insert future shared device, 3 rapid top-ups (1.2M IDR), and post-period review
    db_session.add(Device(
        device_id="DEV-NZ-PEER", customer_id="CUST-NZ-PEER", device_fingerprint="FP-NZ",
        device_type="Android", first_seen_at="2026-10-16T09:00:00Z", last_seen_at="2026-10-20T00:00:00Z", is_emulator=False,
    ))
    for i in range(3):
        db_session.add(Transaction(
            transaction_id=f"T-NZ-FUT-{i}", customer_id="CUST-NZ", device_id="DEV-NZ",
            transaction_timestamp=f"2026-10-16T10:0{i}:00Z", transaction_type="top_up", amount=Decimal("400000.00"),
            currency="IDR", status="successful", merchant_id="MER-1",
        ))
    db_session.add(ReviewedOutcome(
        review_id="REV-NZ", customer_id="CUST-NZ", outcome="confirmed_fraud",
        reviewed_at="2026-11-05T10:00:00Z", reviewer_id="ANALYST-001", review_notes="post-period",
    ))
    db_session.commit()

    # Recompute historical cutoff with same feature snapshot AND force_recompute -> stays 20 / [R01]
    recomputed_same_snap = score_customer(
        db_session, customer_id="CUST-NZ", as_of=hist_as_of,
        feature_snapshot_id=initial["feature_snapshot_id"], force_recompute=True, actor="admin", actor_role="admin",
    )
    assert recomputed_same_snap["score"] == 20
    assert recomputed_same_snap["triggered_rule_ids"] == ["R01"]

    # Later cutoff legitimately observes the new events: R02 (+15) + R04 (+15) + R05 (+15) + R06 (+10) = 55
    later = score_customer(db_session, customer_id="CUST-NZ", as_of="2026-10-16T10:30:00Z")
    assert later["score"] == 55
    assert set(later["triggered_rule_ids"]) == {"R02", "R04", "R05", "R06"}
