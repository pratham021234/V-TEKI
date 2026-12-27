"""Comprehensive Prompt 04 tests: registry, Decimal top-ups, boundaries, idempotency, batch parity, and leakage proof."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import FeatureSnapshot
from app.models.transaction import Transaction
from app.services.feature_registry import FEATURE_REGISTRY
from app.services.feature_service import (
    compute_customer_features_from_data,
    generate_and_persist_features,
    generate_features_batch,
)
from app.services.ingestion_service import run_ingestion
from app.services.normalization_service import normalize_timestamp_utc


def _dev(did, cid, fp, first_seen):
    return Device(device_id=did, customer_id=cid, device_fingerprint=fp, device_type="Android", first_seen_at=first_seen, last_seen_at=first_seen, is_emulator=False)


def _login(eid, cid, did, ts, status="failed"):
    return LoginEvent(event_id=eid, customer_id=cid, device_id=did, event_type="login", event_timestamp=ts, login_status=status, ip_address="10.0.0.1", location="Jakarta")


def _tx(tid, cid, did, ts, tx_type="top_up", amount="100000.00", status="successful"):
    return Transaction(transaction_id=tid, customer_id=cid, device_id=did, transaction_timestamp=ts, transaction_type=tx_type, amount=Decimal(amount), currency="IDR", status=status, merchant_id="MER-1")


def test_unsuccessful_topups_and_lower_boundary_semantics():
    as_of = "2026-10-15T12:00:00Z"
    dev = _dev("DEV-1", "C1", "FP-1", "2026-10-08T12:00:00Z")  # exact 7d lower boundary -> INCLUDED
    dev_old = _dev("DEV-OLD", "C1", "FP-OLD", "2026-10-08T11:59:59Z")  # 1s outside 7d -> EXCLUDED from new_devices_7d
    logins = [
        _login("L-LOW", "C1", "DEV-1", "2026-10-14T12:00:00Z", "failed"),   # exact 24h lower boundary -> INCLUDED
        _login("L-OUT", "C1", "DEV-1", "2026-10-14T11:59:59Z", "failed"),   # 1s outside 24h -> excluded from 24h, in 7d
        _login("L-AT", "C1", "DEV-1", "2026-10-15T12:00:00Z", "failed"),    # exact as_of -> EXCLUDED
    ]
    txns = [
        _tx("T-OK1", "C1", "DEV-1", "2026-10-15T11:00:00Z", "top_up", "200000.10", "successful"),  # exact 1h lower boundary -> INCLUDED
        _tx("T-OK2", "C1", "DEV-1", "2026-10-15T11:30:00Z", "top_up", "100000.20", "successful"),
        _tx("T-FAIL", "C1", "DEV-1", "2026-10-15T11:40:00Z", "top_up", "900000.00", "failed"),     # unsuccessful -> EXCLUDED
        _tx("T-PEND", "C1", "DEV-1", "2026-10-15T11:45:00Z", "top_up", "900000.00", "pending"),    # unsuccessful -> EXCLUDED
        _tx("T-PFAIL", "C1", "DEV-1", "2026-10-15T11:50:00Z", "wallet_purchase", "300000.00", "failed"),  # failed purchase ignored for seq
        _tx("T-HV", "C1", "DEV-1", "2026-10-15T10:00:00Z", "transfer", "500000.00", "successful"),  # exact HV threshold -> INCLUDED
    ]
    out = compute_customer_features_from_data(
        customer_id="C1",
        as_of_utc=as_of,
        devices=[dev, dev_old],
        all_devices_by_fp={"FP-1": [dev], "FP-OLD": [dev_old]},
        logins=logins,
        transactions=txns,
        high_value_tx_threshold=500_000.0,
    )
    f = out["features"]
    assert f["failed_logins_24h"] == 1
    assert f["failed_logins_7d"] == 2
    assert f["new_devices_7d"] == 1
    assert f["topups_1h"] == 2
    assert f["topup_amount_24h"] == 300000.30
    assert out["evidence"]["topup_amount_24h_decimal"] == "300000.30"
    assert f["high_value_transactions_24h"] == 3  # T-FAIL, T-PEND, T-HV >= 500k in 24h
    assert out["evidence"]["high_value_threshold_version"] == "hv-baseline-v1.0"
    assert f["failed_login_to_purchase"] is False  # only failed login was >2h before T-HV, T-PFAIL was failed


def test_timezone_offset_equivalence_and_shared_device_dedup():
    as_of_z = normalize_timestamp_utc("2026-10-15T12:00:00Z")
    as_of_wib = normalize_timestamp_utc("2026-10-15T19:00:00+07:00")
    assert as_of_z == as_of_wib

    d1 = _dev("D1", "C1", "FP-SH", "2026-10-10T00:00:00Z")
    d2 = _dev("D2", "C2", "FP-SH", "2026-10-11T00:00:00Z")
    d2_dup = _dev("D3", "C2", "FP-SH", "2026-10-12T00:00:00Z")  # same peer customer C2 on 2nd device -> counted once!
    out = compute_customer_features_from_data(
        customer_id="C1",
        as_of_utc=as_of_wib,
        devices=[d1],
        all_devices_by_fp={"FP-SH": [d1, d2, d2_dup]},
        logins=[_login("L1", "C1", "D1", "2026-10-15T11:00:00Z", "success")],
        transactions=[],
        high_value_tx_threshold=500_000.0,
    )
    assert out["features"]["shared_device_accounts"] == 1
    assert out["evidence"]["shared_account_ids"] == ["C2"]


def test_snapshot_idempotency_and_versioning(db_session):
    db_session.add(Customer(
        customer_id="CUST-IDEM", full_name="Idem Test", email="idem@example.test", phone="+621",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.commit()

    s1, p1 = generate_and_persist_features(db_session, customer_id="CUST-IDEM", as_of="2026-10-15T12:00:00Z")
    assert p1["idempotent_reused"] is False

    # Repeat same key -> returns existing immutable snapshot without overwriting
    s2, p2 = generate_and_persist_features(db_session, customer_id="CUST-IDEM", as_of="2026-10-15T12:00:00Z")
    assert p2["idempotent_reused"] is True
    assert s2.id == s1.id

    # Different feature_version -> creates separate row, preserving historical snapshot
    s3, p3 = generate_and_persist_features(
        db_session, customer_id="CUST-IDEM", as_of="2026-10-15T12:00:00Z", feature_version="features-v1.1"
    )
    assert p3["idempotent_reused"] is False
    assert s3.id != s1.id
    assert db_session.scalar(select(func.count()).select_from(FeatureSnapshot)) == 2


def test_temporal_leakage_before_and_after_future_insertion(db_session):
    db_session.add(Customer(
        customer_id="CUST-LK", full_name="Leak Proof", email="lk@example.test", phone="+621",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.add(Customer(
        customer_id="CUST-PEER", full_name="Peer", email="peer@example.test", phone="+622",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.add(_dev("DEV-LK", "CUST-LK", "FP-LK", "2026-10-10T00:00:00Z"))
    db_session.add(_login("L-BASE", "CUST-LK", "DEV-LK", "2026-10-15T10:00:00Z", "failed"))
    db_session.add(_tx("T-BASE", "CUST-LK", "DEV-LK", "2026-10-15T11:30:00Z", "top_up", "150000.00"))
    db_session.commit()

    _, before = generate_and_persist_features(db_session, customer_id="CUST-LK", as_of="2026-10-15T12:00:00Z")

    # Insert massive future activity + future shared peer + post-period confirmed_fraud review
    db_session.add(_dev("DEV-PEER", "CUST-PEER", "FP-LK", "2026-10-18T00:00:00Z"))
    for i in range(6):
        db_session.add(_login(f"L-FUT-{i}", "CUST-LK", "DEV-LK", f"2026-10-16T10:0{i}:00Z", "failed"))
    db_session.add(_tx("T-FUT-1", "CUST-LK", "DEV-LK", "2026-10-15T12:00:00Z", "top_up", "999999.00"))
    db_session.add(ReviewedOutcome(
        review_id="REV-LK", customer_id="CUST-LK", outcome="confirmed_fraud",
        reviewed_at="2026-11-05T10:00:00Z", reviewer_id="ANALYST-001", review_notes="future",
    ))
    db_session.commit()

    # Force recompute proves even fresh recomputation is immune to future rows
    _, after = generate_and_persist_features(
        db_session, customer_id="CUST-LK", as_of="2026-10-15T12:00:00Z", force_recompute=True
    )
    assert before["features"] == after["features"]


def test_batch_vs_single_consistency_and_feature_api(client, db_session, admin_headers, analyst_headers, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    as_of = "2026-10-31T23:59:59Z"

    # Registry endpoint (public)
    reg = client.get("/api/v1/features/registry")
    assert reg.status_code == 200
    assert reg.json()["feature_count"] == len(FEATURE_REGISTRY)
    assert reg.json()["reviewed_outcomes_excluded"] is True

    # Analyst blocked from batch endpoint
    assert client.post("/api/v1/features/batch", headers=analyst_headers, json={"as_of": as_of}).status_code == 403
    assert client.post("/api/v1/features/generate", headers=analyst_headers, json={"as_of": as_of}).status_code == 403

    # Admin batch generation succeeds
    batch_resp = client.post("/api/v1/features/batch", headers=admin_headers, json={"as_of": as_of})
    assert batch_resp.status_code == 200
    assert batch_resp.json()["customers_processed"] == 300

    # Compare batch snapshot vs fresh single computation on CUST-1001
    batch_snap = client.get(f"/api/v1/features/CUST-1001?as_of={as_of}", headers=analyst_headers).json()
    _, single_fresh = generate_and_persist_features(
        db_session, customer_id="CUST-1001", as_of=as_of, force_recompute=True
    )
    assert batch_snap["features"] == single_fresh["features"]

    # History endpoint with pagination
    hist = client.get("/api/v1/features/CUST-1001/history?offset=0&limit=10", headers=analyst_headers)
    assert hist.status_code == 200
    assert hist.json()["total"] >= 1
    assert client.get("/api/v1/features/CUST-NOPE/history", headers=analyst_headers).status_code == 404
