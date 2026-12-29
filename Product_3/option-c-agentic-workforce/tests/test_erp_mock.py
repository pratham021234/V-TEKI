"""Stage 6 unit tests for the deterministic mock ERP / Finance adapter."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.integrations.erp_mock import ErpMockAdapter
from app.schemas.integration import IntegrationErrorCode, SimulatedFailureMode


def _valid_payload(**overrides):
    base = {
        "request_id": "REQ-2026-10001",
        "invoice_number": "INV-2026-101",
        "payee_name": "PT Sinar Jaya",
        "amount": Decimal("12500000.00"),
        "currency": "IDR",
        "request_status": "APPROVED",
    }
    base.update(overrides)
    return base


def test_erp_valid_invoice_succeeds_without_real_funds_transfer():
    adapter = ErpMockAdapter()
    resp = adapter.simulate(_valid_payload())
    assert resp.success is True
    assert resp.simulated is True
    assert resp.integration_name == "mock_erp_finance"
    assert resp.operation == "create_payment_instruction"
    assert resp.external_reference.startswith("SIM-ERP-")
    assert resp.result["amount"] == "12500000.00"
    assert resp.result["currency"] == "IDR"
    assert resp.result["funds_transferred"] is False


def test_erp_missing_payee_and_invoice_reference_rejected():
    adapter = ErpMockAdapter()
    no_payee = _valid_payload()
    no_payee.pop("payee_name")
    r1 = adapter.simulate(no_payee)
    assert r1.success is False
    assert r1.external_reference is None
    assert r1.error_code == IntegrationErrorCode.MISSING_REQUIRED_FIELD.value

    no_inv = _valid_payload()
    no_inv.pop("invoice_number")
    r2 = adapter.simulate(no_inv)
    assert r2.success is False
    assert r2.external_reference is None
    assert r2.error_code == IntegrationErrorCode.MISSING_REQUIRED_FIELD.value


@pytest.mark.parametrize("bad_amount", [0, Decimal("0.00"), Decimal("-500000.00"), 12.5, "around 5 million", "12,50,000"])
def test_erp_invalid_zero_negative_float_and_ambiguous_amounts_rejected(bad_amount):
    adapter = ErpMockAdapter()
    resp = adapter.simulate(_valid_payload(amount=bad_amount))
    assert resp.success is False
    assert resp.external_reference is None
    assert resp.error_code == IntegrationErrorCode.INVALID_PAYLOAD.value


@pytest.mark.parametrize(
    ("bad_currency", "expected_code"),
    [
        ("USD", IntegrationErrorCode.INVALID_PAYLOAD.value),
        ("EUR", IntegrationErrorCode.INVALID_PAYLOAD.value),
        ("SGD", IntegrationErrorCode.INVALID_PAYLOAD.value),
        ("", IntegrationErrorCode.MISSING_REQUIRED_FIELD.value),
    ],
)
def test_erp_unsupported_currency_rejected(bad_currency: str, expected_code: str):
    adapter = ErpMockAdapter()
    resp = adapter.simulate(_valid_payload(currency=bad_currency))
    assert resp.success is False
    assert resp.external_reference is None
    assert resp.error_code == expected_code


def test_erp_simulated_failure_injection():
    adapter = ErpMockAdapter(failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE)
    resp = adapter.simulate(_valid_payload())
    assert resp.success is False
    assert resp.simulated is True
    assert resp.external_reference is None
    assert resp.error_code == IntegrationErrorCode.SIMULATED_SERVICE_UNAVAILABLE.value
