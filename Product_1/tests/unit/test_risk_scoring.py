"""Unit tests for deterministic explainable risk scoring."""

from app.services.reason_registry import REASON_CODES
from app.services.risk_engine import evaluate_rules


def test_score_capped_at_100_and_reason_codes_registered():
    feats = {
        "failed_logins_24h": 8,
        "topups_1h": 5,
        "new_device_failed_login_high_value_seq": True,
        "topup_amount_24h": 2_000_000.0,
        "rapid_transactions_10m": 4,
        "high_value_transactions_24h": 3,
        "shared_device_accounts": 2,
    }
    res = evaluate_rules(feats)
    assert res["score"] == 100.0
    assert res["category"] == "critical"
    assert res["method_version"] == "risk-rules-v1.0"
    assert res["requires_human_review"] is True
    for code in res["reason_codes"]:
        assert code in REASON_CODES


def test_scoring_is_deterministic():
    feats = {"failed_logins_24h": 6, "topups_1h": 3, "topup_amount_24h": 1_200_000.0, "shared_device_accounts": 0}
    r1 = evaluate_rules(feats)
    r2 = evaluate_rules(feats)
    assert r1 == r2
    assert r1["score"] == 50.0
    assert r1["category"] == "medium"


def test_zero_signals_scores_zero_low():
    feats = {
        "failed_logins_24h": 1,
        "topups_1h": 1,
        "new_device_failed_login_high_value_seq": False,
        "topup_amount_24h": 150_000.0,
        "rapid_transactions_10m": 1,
        "high_value_transactions_24h": 0,
        "shared_device_accounts": 0,
    }
    res = evaluate_rules(feats)
    assert res["score"] == 0.0
    assert res["category"] == "low"
    assert res["reasons"] == []
