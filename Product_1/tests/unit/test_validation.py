"""Unit tests for CSV row validation rules."""

from app.services.validation_service import (
    validate_csv_headers,
    validate_customer_row,
    validate_login_event_row,
    validate_reviewed_outcome_row,
    validate_transaction_row,
)


def test_missing_csv_headers_detected():
    missing = validate_csv_headers("customers", ["customer_id", "full_name"])
    assert "email" in missing
    assert "legacy_blocked" in missing


def test_valid_customer_row_normalized():
    res = validate_customer_row({
        "customer_id": " cust-1001 ",
        "full_name": "Alice Test",
        "email": "ALICE@EXAMPLE.TEST",
        "phone": "+628111",
        "account_created_at": "2026-09-01",
        "account_status": " ACTIVE ",
        "legacy_blocked": "true",
        "country": " id ",
        "created_at": "2026-09-01T00:00:00Z",
    })
    assert res.valid is True
    assert res.normalized["customer_id"] == "CUST-1001"
    assert res.normalized["legacy_blocked"] is True
    assert res.normalized["account_status"] == "active"


def test_negative_and_invalid_transaction_amounts_rejected():
    base = {
        "transaction_id": "TXN-1",
        "customer_id": "CUST-1001",
        "device_id": "DEV-0001",
        "transaction_timestamp": "2026-10-10T10:00:00Z",
        "transaction_type": "top_up",
        "currency": "IDR",
        "status": "successful",
        "merchant_id": "MER-001",
    }
    neg = validate_transaction_row({**base, "amount": "-5000"}, {"CUST-1001"}, {"DEV-0001"})
    assert neg.valid is False
    assert neg.reason_code == "NEGATIVE_OR_ZERO_AMOUNT"

    nan = validate_transaction_row({**base, "amount": "abc"}, {"CUST-1001"}, {"DEV-0001"})
    assert nan.valid is False
    assert nan.reason_code == "INVALID_AMOUNT"


def test_invalid_login_status_and_unknown_tx_type():
    lr = validate_login_event_row(
        {
            "event_id": "L-1",
            "customer_id": "CUST-1",
            "device_id": "DEV-1",
            "event_type": "login",
            "event_timestamp": "2026-10-10T10:00:00Z",
            "login_status": "timeout_unknown",
            "ip_address": "10.0.0.1",
            "location": "Jakarta",
        },
        {"CUST-1"},
        {"DEV-1"},
    )
    assert not lr.valid and lr.reason_code == "INVALID_LOGIN_STATUS"

    tr = validate_transaction_row(
        {
            "transaction_id": "T-1",
            "customer_id": "CUST-1",
            "device_id": "DEV-1",
            "transaction_timestamp": "2026-10-10T10:00:00Z",
            "transaction_type": "crypto_swap",
            "amount": "10000",
            "currency": "IDR",
            "status": "successful",
            "merchant_id": "MER-1",
        },
        {"CUST-1"},
        {"DEV-1"},
    )
    assert not tr.valid and tr.reason_code == "UNKNOWN_TRANSACTION_TYPE"


def test_pre_period_reviewed_outcome_quarantined():
    res = validate_reviewed_outcome_row(
        {
            "review_id": "REV-1",
            "customer_id": "CUST-1",
            "outcome": "confirmed_fraud",
            "reviewed_at": "2026-10-15T10:00:00Z",
            "reviewer_id": "A-1",
            "review_notes": "too early",
        },
        {"CUST-1"},
    )
    assert not res.valid and res.reason_code == "PRE_PERIOD_REVIEW_DATE"
