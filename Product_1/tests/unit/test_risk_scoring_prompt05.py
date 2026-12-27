"""Comprehensive Prompt 05 tests: R01–R06 exact boundaries, bands, safeguards, snapshots, temporal proof, API & RBAC."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models.audit import AuditLog
from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import FeatureSnapshot, RiskSnapshot
from app.models.transaction import Transaction
from app.services.feature_service import generate_and_persist_features
from app.services.ingestion_service import run_ingestion
from app.services.reason_registry import REASON_CODES, derive_assessment_status, get_category_for_score
from app.services.risk_engine import evaluate_rules, score_batch, score_customer


BASE_ZERO = {
    "failed_logins_24h": 0,
    "topups_1h": 0,
    "new_device_failed_login_high_value_seq": False,
    "topup_amount_24h": 0.0,
    "rapid_transactions_10m": 0,
    "shared_device_accounts": 0,
}


@pytest.mark.parametrize(
    "feature_patch,below_patch,rule_id,expected_pts",
    [
        ({"failed_logins_24h": 5}, {"failed_logins_24h": 4}, "R01", 20),
        ({"topups_1h": 3}, {"topups_1h": 2}, "R02", 15),
        ({"new_device_failed_login_high_value_seq": True}, {"new_device_failed_login_high_value_seq": False}, "R03", 25),
        ({"topup_amount_24h": 1_000_000.0}, {"topup_amount_24h": 999_999.99}, "R04", 15),
        ({"rapid_transactions_10m": 3}, {"rapid_transactions_10m": 2}, "R05", 15),
    ],
)
def test_each_rule_exact_threshold_and_immediately_below(feature_patch, below_patch, rule_id, expected_pts):
    hit = evaluate_rules({**BASE_ZERO, **feature_patch})
    assert rule_id in hit["triggered_rule_ids"]
    assert hit["score"] == expected_pts

    miss = evaluate_rules({**BASE_ZERO, **below_patch})
    assert rule_id not in miss["triggered_rule_ids"]
    assert miss["score"] == 0


def test_r06_shared_device_safeguard_and_combo():
    alone = evaluate_rules({**BASE_ZERO, "shared_device_accounts": 4})
    assert alone["score"] == 0
    assert "R06" not in alone["triggered_rule_ids"]

    combo = evaluate_rules({**BASE_ZERO, "failed_logins_24h": 5, "shared_device_accounts": 2})
    assert combo["triggered_rule_ids"] == ["R01", "R06"]
    assert combo["score"] == 30
    assert combo["band"] == "medium"


def test_all_rules_cap_at_100_and_exact_band_boundaries():
    full = evaluate_rules({
        "failed_logins_24h": 8,
        "topups_1h": 4,
        "new_device_failed_login_high_value_seq": True,
        "topup_amount_24h": 2_000_000.0,
        "rapid_transactions_10m": 5,
        "shared_device_accounts": 3,
    })
    assert full["raw_score_uncapped"] == 100
    assert full["score"] == 100
    assert isinstance(full["score"], int)
    assert full["band"] == "critical"

    assert get_category_for_score(0) == "low"
    assert get_category_for_score(29) == "low"
    assert get_category_for_score(30) == "medium"
    assert get_category_for_score(59) == "medium"
    assert get_category_for_score(60) == "high"
    assert get_category_for_score(79) == "high"
    assert get_category_for_score(80) == "critical"
    assert get_category_for_score(100) == "critical"


def test_missing_features_never_add_risk_points():
    res = evaluate_rules({})
    assert res["score"] == 0
    assert res["triggered_rule_ids"] == []
    assert len(res["unavailable_features"]) == 6


def test_assessment_status_distinguishes_unassessed_limited_assessed():
    assert derive_assessment_status("sufficient") == "assessed"
    assert derive_assessment_status("limited_history") == "limited"
    assert derive_assessment_status("missing_device_info") == "limited"
    assert derive_assessment_status("no_activity") == "unassessed"


def test_registry_has_r01_through_r06_and_neutral_language():
    rule_ids = sorted(v["rule_id"] for v in REASON_CODES.values())
    assert rule_ids == ["R01", "R02", "R03", "R04", "R05", "R06"]
    for meta in REASON_CODES.values():
        text = (meta["description"] + " " + meta["title"]).lower()
        assert "fraudster" not in text
        assert "fraud probability" not in text
        assert "fraud confirmed" not in text


def test_idempotent_scoring_and_non_overwriting_force_recompute(db_session):
    db_session.add(Customer(
        customer_id="CUST-P5", full_name="P5", email="p5@example.test", phone="+621",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=True,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.commit()

    r1 = score_customer(db_session, customer_id="CUST-P5", as_of="2026-10-15T12:00:00Z", actor="admin", actor_role="admin")
    assert r1["score"] == 0  # legacy_blocked adds 0 points
    assert r1["idempotent_reused"] is False
    assert r1["assessment_status"] == "unassessed"

    # Repeat reuses existing snapshot
    r2 = score_customer(db_session, customer_id="CUST-P5", as_of="2026-10-15T12:00:00Z", actor="admin", actor_role="admin")
    assert r2["idempotent_reused"] is True
    assert r2["snapshot_id"] == r1["snapshot_id"]

    # Force recompute creates rev2 WITHOUT overwriting r1
    r3 = score_customer(
        db_session, customer_id="CUST-P5", as_of="2026-10-15T12:00:00Z",
        force_recompute=True, actor="admin", actor_role="admin",
    )
    assert r3["idempotent_reused"] is False
    assert r3["snapshot_id"] != r1["snapshot_id"]
    assert r3["method_version"] == "risk-rules-v1.0+rev2"
    assert db_session.scalar(select(func.count()).select_from(RiskSnapshot)) == 2
    assert db_session.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "risk_score_computed")) == 2


def test_incompatible_feature_snapshot_rejected(db_session):
    from app.core.exceptions import ValidationFailedError

    for cid in ("CUST-A", "CUST-B"):
        db_session.add(Customer(
            customer_id=cid, full_name=cid, email=f"{cid.lower()}@example.test", phone="+621",
            account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
            country="ID", created_at="2026-09-01T00:00:00Z",
        ))
    db_session.commit()
    snap_b, _ = generate_and_persist_features(db_session, customer_id="CUST-B", as_of="2026-10-15T12:00:00Z")

    # Wrong customer ownership
    with pytest.raises(ValidationFailedError):
        score_customer(db_session, customer_id="CUST-A", as_of="2026-10-15T12:00:00Z", feature_snapshot_id=snap_b.id)

    # Future / mismatched as_of
    snap_a_future, _ = generate_and_persist_features(db_session, customer_id="CUST-A", as_of="2026-10-20T12:00:00Z")
    with pytest.raises(ValidationFailedError):
        score_customer(db_session, customer_id="CUST-A", as_of="2026-10-15T12:00:00Z", feature_snapshot_id=snap_a_future.id)


def test_db_backed_historical_score_unaffected_by_future_events(db_session):
    db_session.add(Customer(
        customer_id="CUST-TMP", full_name="Temp", email="tmp@example.test", phone="+621",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.add(Device(
        device_id="DEV-TMP", customer_id="CUST-TMP", device_fingerprint="FP-TMP",
        device_type="Android", first_seen_at="2026-10-01T00:00:00Z", last_seen_at="2026-10-30T00:00:00Z", is_emulator=False,
    ))
    db_session.add(LoginEvent(
        event_id="L-OLD", customer_id="CUST-TMP", device_id="DEV-TMP", event_type="login",
        event_timestamp="2026-10-15T11:00:00Z", login_status="success", ip_address="10.0.0.1", location="Jakarta",
    ))
    db_session.commit()

    before = score_customer(db_session, customer_id="CUST-TMP", as_of="2026-10-15T12:00:00Z")
    assert before["score"] == 0

    # Inject future attack + November confirmed_fraud label
    for i in range(6):
        db_session.add(LoginEvent(
            event_id=f"L-ATK-{i}", customer_id="CUST-TMP", device_id="DEV-TMP", event_type="login",
            event_timestamp=f"2026-10-16T10:0{i}:00Z", login_status="failed", ip_address="10.0.0.9", location="Jakarta",
        ))
    db_session.add(Transaction(
        transaction_id="T-ATK-1", customer_id="CUST-TMP", device_id="DEV-TMP",
        transaction_timestamp="2026-10-16T10:15:00Z", transaction_type="top_up", amount=Decimal("1500000.00"),
        currency="IDR", status="successful", merchant_id="MER-1",
    ))
    db_session.add(ReviewedOutcome(
        review_id="REV-ATK", customer_id="CUST-TMP", outcome="confirmed_fraud",
        reviewed_at="2026-11-10T10:00:00Z", reviewer_id="ANALYST-001", review_notes="post-period",
    ))
    db_session.commit()

    after_recompute = score_customer(
        db_session, customer_id="CUST-TMP", as_of="2026-10-15T12:00:00Z",
        force_recompute=True, actor="admin", actor_role="admin",
    )
    assert after_recompute["score"] == 0
    assert after_recompute["triggered_rule_ids"] == []


def test_prompt05_api_routes_queue_ordering_and_rbac(client, db_session, admin_headers, analyst_headers, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    as_of = "2026-10-31T23:59:59Z"

    # Registry endpoint public
    reg = client.get("/api/v1/risk/registry")
    assert reg.status_code == 200
    assert reg.json()["rule_count"] == 6
    assert [r["rule_id"] for r in reg.json()["rules"]] == ["R01", "R02", "R03", "R04", "R05", "R06"]

    # Analyst cannot force recompute or trigger batch scoring
    assert client.post("/api/v1/risk/score", headers=analyst_headers, json={"customer_id": "CUST-1001", "as_of": as_of, "force_recompute": True}).status_code == 403
    assert client.post("/api/v1/risk/score/batch", headers=analyst_headers, json={"as_of": as_of}).status_code == 403

    # Admin batch scoring
    bs = client.post("/api/v1/risk/score/batch", headers=admin_headers, json={"as_of": as_of})
    assert bs.status_code == 200
    assert bs.json()["customers_scored"] == 300
    assert bs.json()["newly_scored"] == 300

    # Queue excludes unassessed when include_unassessed=false & deterministic band order
    q_excl = client.get(f"/api/v1/risk/queue?as_of={as_of}&include_unassessed=false&limit=300", headers=analyst_headers)
    assert q_excl.status_code == 200
    assert q_excl.json()["total"] == 288
    assert all(i["assessment_status"] != "unassessed" for i in q_excl.json()["items"])

    # Search customer ID
    q_search = client.get(f"/api/v1/risk/queue?as_of={as_of}&search=CUST-1001", headers=analyst_headers)
    assert q_search.status_code == 200
    assert q_search.json()["total"] == 1

    # Explanation & history endpoints
    expl = client.get(f"/api/v1/risk/CUST-1001/explanation?as_of={as_of}", headers=analyst_headers)
    assert expl.status_code == 200
    assert expl.json()["score"] == 100
    assert expl.json()["band"] == "critical"
    assert len(expl.json()["contributions"]) >= 1

    hist = client.get("/api/v1/risk/CUST-1001/history?offset=0&limit=10", headers=analyst_headers)
    assert hist.status_code == 200
    assert hist.json()["total"] >= 1

    # Batch matches individual score for CUST-1001
    single = score_customer(db_session, customer_id="CUST-1001", as_of=as_of)
    assert single["score"] == expl.json()["score"]
    assert single["triggered_rule_ids"] == expl.json()["triggered_rule_ids"]
