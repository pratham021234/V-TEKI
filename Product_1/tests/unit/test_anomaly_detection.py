"""Unit tests for Isolation Forest anomaly ranking and prerequisite handling."""

from app.services.anomaly_service import fit_and_score_isolation_forest


def test_isolation_forest_unavailable_when_insufficient_samples():
    res = fit_and_score_isolation_forest(
        customer_ids=["C1", "C2", "C3"],
        feature_rows=[{"failed_logins_24h": i} for i in range(3)],
        min_samples=20,
    )
    assert res["status"] == "unavailable"
    assert res["actual_samples"] == 3
    assert res["required_min_samples"] == 20


def test_isolation_forest_unavailable_when_zero_variance():
    res = fit_and_score_isolation_forest(
        customer_ids=[f"C{i}" for i in range(25)],
        feature_rows=[{"failed_logins_24h": 0, "topups_1h": 0} for _ in range(25)],
        min_samples=20,
    )
    assert res["status"] == "unavailable"
    assert "zero variance" in res["reason"].lower()


def test_isolation_forest_ranks_outlier_highest_and_is_reproducible():
    ids = [f"C{i}" for i in range(30)]
    rows = [
        {"failed_logins_24h": i % 2, "failed_logins_7d": i % 3, "new_devices_7d": 0, "unique_devices_30d": 1,
         "shared_device_accounts": 0, "topups_1h": 0, "topup_amount_24h": 100_000, "high_value_transactions_24h": 0,
         "rapid_transactions_10m": 1, "failed_login_to_purchase": False}
        for i in range(29)
    ]
    rows.append({
        "failed_logins_24h": 12, "failed_logins_7d": 20, "new_devices_7d": 4, "unique_devices_30d": 6,
        "shared_device_accounts": 3, "topups_1h": 7, "topup_amount_24h": 4_000_000, "high_value_transactions_24h": 5,
        "rapid_transactions_10m": 6, "failed_login_to_purchase": True,
    })
    r1 = fit_and_score_isolation_forest(customer_ids=ids, feature_rows=rows, min_samples=20, random_state=42)
    r2 = fit_and_score_isolation_forest(customer_ids=ids, feature_rows=rows, min_samples=20, random_state=42)
    assert r1["status"] == "available"
    assert r1["scores"] == r2["scores"]
    assert r1["scores"]["C29"] == max(r1["scores"].values())
    assert 0.0 <= r1["scores"]["C29"] <= 100.0
    assert len(r1["z_drivers"]["C29"]) > 0
