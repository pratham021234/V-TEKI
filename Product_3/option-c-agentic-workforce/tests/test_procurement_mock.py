"""Stage 6 unit tests for the deterministic mock Procurement / Asset adapter."""

from __future__ import annotations

from app.integrations.procurement_mock import ProcurementMockAdapter
from app.schemas.integration import IntegrationErrorCode, SimulatedFailureMode


def _valid_payload(**overrides):
    base = {
        "request_id": "REQ-2026-40001",
        "employee_id": "EMP-003",
        "equipment_description": "laptop",
        "quantity": 1,
        "specifications": ["32 GB RAM"],
        "justification": "Software engineering replacement",
        "request_status": "APPROVED",
    }
    base.update(overrides)
    return base


def test_procurement_valid_equipment_request_succeeds_without_real_order():
    adapter = ProcurementMockAdapter()
    resp = adapter.simulate(_valid_payload())
    assert resp.success is True
    assert resp.simulated is True
    assert resp.integration_name == "mock_procurement_assets"
    assert resp.operation == "create_equipment_request"
    assert resp.external_reference.startswith("SIM-PROC-")
    assert resp.result["equipment_description"] == "laptop"
    assert resp.result["real_order_placed"] is False


def test_procurement_missing_required_fields_rejected():
    adapter = ProcurementMockAdapter()
    for field in ("employee_id", "equipment_description", "quantity"):
        payload = _valid_payload()
        payload.pop(field)
        resp = adapter.simulate(payload)
        assert resp.success is False
        assert resp.external_reference is None
        assert resp.error_code == IntegrationErrorCode.MISSING_REQUIRED_FIELD.value


def test_procurement_invalid_quantity_and_blank_description_rejected():
    adapter = ProcurementMockAdapter()
    for bad_qty in (0, -1):
        resp = adapter.simulate(_valid_payload(quantity=bad_qty))
        assert resp.success is False
        assert resp.error_code == IntegrationErrorCode.INVALID_PAYLOAD.value

    blank = adapter.simulate(_valid_payload(equipment_description="   "))
    assert blank.success is False
    assert blank.error_code == IntegrationErrorCode.MISSING_REQUIRED_FIELD.value


def test_procurement_simulated_failure_injection():
    adapter = ProcurementMockAdapter()
    resp = adapter.simulate(_valid_payload(), failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE)
    assert resp.success is False
    assert resp.simulated is True
    assert resp.external_reference is None
    assert resp.error_code == IntegrationErrorCode.SIMULATED_SERVICE_UNAVAILABLE.value
