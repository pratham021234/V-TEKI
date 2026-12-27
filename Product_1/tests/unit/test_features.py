"""Unit tests for point-in-time feature engineering."""

from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.transaction import Transaction
from app.services.feature_service import compute_customer_features_from_data


def _dev(did, cid, fp, first_seen):
    return Device(device_id=did, customer_id=cid, device_fingerprint=fp, device_type="Android", first_seen_at=first_seen, last_seen_at=first_seen, is_emulator=False)


def _login(eid, cid, did, ts, status="failed"):
    return LoginEvent(event_id=eid, customer_id=cid, device_id=did, event_type="login", event_timestamp=ts, login_status=status, ip_address="10.0.0.1", location="Jakarta")


def _tx(tid, cid, did, ts, tx_type="top_up", amount=100_000.0):
    return Transaction(transaction_id=tid, customer_id=cid, device_id=did, transaction_timestamp=ts, transaction_type=tx_type, amount=amount, currency="IDR", status="successful", merchant_id="MER-1")


def test_window_boundaries_and_sequence_features():
    as_of = "2026-10-15T12:00:00Z"
    dev1 = _dev("DEV-1", "C1", "FP-1", "2026-10-14T08:00:00Z")
    logins = [
        _login("L1", "C1", "DEV-1", "2026-10-15T11:30:00Z", "failed"),   # in 24h
        _login("L2", "C1", "DEV-1", "2026-10-15T11:40:00Z", "failed"),   # in 24h
        _login("L2", "C1", "DEV-1", "2026-10-15T11:40:00Z", "failed"),   # duplicate ID ignored
        _login("L3", "C1", "DEV-1", "2026-10-14T11:59:59Z", "failed"),   # outside 24h, in 7d
        _login("L4", "C1", "DEV-1", "2026-10-15T12:00:00Z", "failed"),   # AT as_of -> EXCLUDED
        _login("L5", "C1", "DEV-1", "2026-10-15T12:05:00Z", "failed"),   # AFTER as_of -> EXCLUDED
    ]
    txns = [
        _tx("T1", "C1", "DEV-1", "2026-10-15T11:50:00Z", "top_up", 400_000),
        _tx("T2", "C1", "DEV-1", "2026-10-15T11:53:00Z", "top_up", 300_000),
        _tx("T3", "C1", "DEV-1", "2026-10-15T11:56:00Z", "wallet_purchase", 700_000),
        _tx("T4", "C1", "DEV-1", "2026-10-15T12:00:00Z", "top_up", 900_000),  # AT as_of -> EXCLUDED
    ]
    out = compute_customer_features_from_data(
        customer_id="C1",
        as_of_utc=as_of,
        devices=[dev1],
        all_devices_by_fp={"FP-1": [dev1]},
        logins=logins,
        transactions=txns,
        high_value_tx_threshold=500_000.0,
    )
    f = out["features"]
    assert f["failed_logins_24h"] == 2
    assert f["failed_logins_7d"] == 3
    assert f["new_devices_7d"] == 1
    assert f["unique_devices_30d"] == 1
    assert f["topups_1h"] == 2
    assert f["topup_amount_24h"] == 700_000.0
    assert f["high_value_transactions_24h"] == 1
    assert f["rapid_transactions_10m"] == 3
    assert f["failed_login_to_purchase"] is True
    assert f["new_device_failed_login_high_value_seq"] is True
    assert out["observation_status"] == "sufficient"


def test_no_activity_and_missing_device_distinguished():
    out_empty = compute_customer_features_from_data(
        customer_id="C-EMPTY",
        as_of_utc="2026-10-15T12:00:00Z",
        devices=[],
        all_devices_by_fp={},
        logins=[],
        transactions=[],
        high_value_tx_threshold=500_000.0,
    )
    assert out_empty["observation_status"] == "no_activity"
    assert "no_prior_events" in out_empty["missing_data_flags"]
    assert "missing_device_info" in out_empty["missing_data_flags"]

    out_nodev = compute_customer_features_from_data(
        customer_id="C-NODEV",
        as_of_utc="2026-10-15T12:00:00Z",
        devices=[],
        all_devices_by_fp={},
        logins=[_login("L1", "C-NODEV", "DEV-X", "2026-10-15T10:00:00Z", "success")],
        transactions=[],
        high_value_tx_threshold=500_000.0,
    )
    assert out_nodev["observation_status"] == "missing_device_info"
