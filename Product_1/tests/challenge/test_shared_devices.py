"""Challenge tests: shared devices and legacy_blocked safeguards."""

from app.services.risk_engine import evaluate_rules


def test_shared_device_alone_scores_zero():
    result = evaluate_rules({
        "failed_logins_24h": 0,
        "topups_1h": 0,
        "new_device_failed_login_high_value_seq": False,
        "topup_amount_24h": 120_000.0,
        "rapid_transactions_10m": 1,
        "high_value_transactions_24h": 0,
        "shared_device_accounts": 3,
    })
    assert result["score"] == 0.0
    assert "SHARED_DEVICE_WITH_SIGNALS" not in result["reason_codes"]


def test_shared_device_with_independent_signal_adds_context_points():
    result = evaluate_rules({
        "failed_logins_24h": 6,
        "topups_1h": 0,
        "new_device_failed_login_high_value_seq": False,
        "topup_amount_24h": 0.0,
        "rapid_transactions_10m": 0,
        "high_value_transactions_24h": 0,
        "shared_device_accounts": 2,
    })
    assert "FAILED_LOGIN_SPIKE" in result["reason_codes"]
    assert "SHARED_DEVICE_WITH_SIGNALS" in result["reason_codes"]
    assert result["score"] == 30.0
