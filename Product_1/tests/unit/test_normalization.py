"""Unit tests for normalization helpers."""

import pytest

from app.services.normalization_service import (
    normalize_bool,
    normalize_id,
    normalize_login_status,
    normalize_timestamp_utc,
    normalize_transaction_type,
)


def test_normalize_id_strips_and_uppercases():
    assert normalize_id("  cust-1001 ") == "CUST-1001"
    assert normalize_id("dev  0002") == "DEV-0002"
    assert normalize_id("") == ""
    assert normalize_id(None) == ""


def test_normalize_mixed_valid_timestamps_to_utc():
    assert normalize_timestamp_utc("2026-10-12T15:30:00Z") == "2026-10-12T15:30:00Z"
    assert normalize_timestamp_utc("2026-10-12T22:30:00+07:00") == "2026-10-12T15:30:00Z"
    assert normalize_timestamp_utc("12/10/2026 15:30:00") == "2026-10-12T15:30:00Z"
    assert normalize_timestamp_utc("2026-10-12 15:30:00") == "2026-10-12T15:30:00Z"
    assert normalize_timestamp_utc("2026-10-12") == "2026-10-12T00:00:00Z"


@pytest.mark.parametrize("bad_ts", ["", "not-a-date", "2026-13-45T99:00:00Z", "32/01/2026 10:00:00"])
def test_normalize_invalid_timestamps_raise(bad_ts: str):
    with pytest.raises(ValueError):
        normalize_timestamp_utc(bad_ts)


def test_normalize_enums_and_booleans():
    assert normalize_login_status(" Success ") == "success"
    assert normalize_login_status("LOGIN_FAILED") == "failed"
    assert normalize_login_status("maybe") == "maybe"
    assert normalize_transaction_type(" TOP-UP ") == "top_up"
    assert normalize_transaction_type("purchase") == "wallet_purchase"
    assert normalize_bool("TRUE") is True
    assert normalize_bool("false") is False
    with pytest.raises(ValueError):
        normalize_bool("perhaps")
