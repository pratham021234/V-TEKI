"""Stage 6 unit tests for the deterministic mock IAM adapter."""

from __future__ import annotations

from app.integrations.iam_mock import IamMockAdapter
from app.schemas.integration import IntegrationErrorCode, SimulatedFailureMode


def _valid_payload(**overrides):
    base = {
        "request_id": "REQ-2026-20001",
        "employee_id": "EMP-001",
        "target_system": "Salesforce",
        "requested_access_level": "read_only",
        "justification": "Quarterly pipeline reporting",
        "request_status": "APPROVED",
    }
    base.update(overrides)
    return base


def test_iam_valid_access_request_succeeds_without_real_account_change():
    adapter = IamMockAdapter()
    resp = adapter.simulate(_valid_payload())
    assert resp.success is True
    assert resp.simulated is True
    assert resp.integration_name == "mock_iam_access"
    assert resp.operation == "provision_system_role"
    assert resp.external_reference.startswith("SIM-IAM-")
    assert resp.result["target_system"] == "Salesforce"
    assert resp.result["real_account_modified"] is False


def test_iam_missing_required_fields_rejected():
    adapter = IamMockAdapter()
    for field in ("employee_id", "target_system", "requested_access_level"):
        payload = _valid_payload()
        payload.pop(field)
        resp = adapter.simulate(payload)
        assert resp.success is False
        assert resp.external_reference is None
        assert resp.error_code == IntegrationErrorCode.MISSING_REQUIRED_FIELD.value


def test_iam_malformed_employee_id_and_blank_system_rejected():
    adapter = IamMockAdapter()
    assert adapter.simulate(_valid_payload(employee_id="EMP 001; DROP")).success is False
    assert adapter.simulate(_valid_payload(target_system="   ")).success is False


def test_iam_simulated_failure_injection():
    adapter = IamMockAdapter()
    resp = adapter.simulate(_valid_payload(), failure_mode=SimulatedFailureMode.EXTERNAL_REJECTION)
    assert resp.success is False
    assert resp.simulated is True
    assert resp.external_reference is None
    assert resp.error_code == IntegrationErrorCode.SIMULATED_EXTERNAL_REJECTION.value
