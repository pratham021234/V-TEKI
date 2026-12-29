"""Stage 6 tests for shared mock integration contracts, invariants, and security boundaries."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.states import RequestCategory
from app.integrations import (
    BaseMockIntegration,
    ErpMockAdapter,
    HrMockAdapter,
    IamMockAdapter,
    ProcurementMockAdapter,
    get_default_registry,
)
from app.schemas.integration import (
    IntegrationErrorCode,
    IntegrationResponse,
    SimulatedFailureMode,
)
from app.services.audit_service import AuditAction


_VALID_SAMPLES = (
    (
        ErpMockAdapter(),
        {
            "request_id": "REQ-2026-90001",
            "invoice_number": "INV-2026-901",
            "payee_name": "PT Nusantara Supply",
            "amount": Decimal("8500000.00"),
            "currency": "IDR",
            "request_status": "APPROVED",
        },
    ),
    (
        IamMockAdapter(),
        {
            "request_id": "REQ-2026-90002",
            "employee_id": "EMP-001",
            "target_system": "Salesforce",
            "requested_access_level": "read_only",
            "request_status": "APPROVED",
        },
    ),
    (
        HrMockAdapter(),
        {
            "request_id": "REQ-2026-90003",
            "employee_id": "EMP-002",
            "start_date": date(2027, 1, 5),
            "end_date": date(2027, 1, 6),
            "duration_days": 2,
            "leave_type": "annual",
            "request_status": "APPROVED",
        },
    ),
    (
        ProcurementMockAdapter(),
        {
            "request_id": "REQ-2026-90004",
            "employee_id": "EMP-003",
            "equipment_description": "laptop",
            "quantity": 1,
            "specifications": ["32 GB RAM"],
            "request_status": "APPROVED",
        },
    ),
)


def test_all_adapters_implement_base_interface_and_common_response_schema():
    for adapter, payload in _VALID_SAMPLES:
        assert isinstance(adapter, BaseMockIntegration)
        assert isinstance(adapter.supported_category, RequestCategory)
        resp = adapter.simulate(payload)
        assert isinstance(resp, IntegrationResponse)
        assert resp.success is True
        assert resp.simulated is True
        assert resp.external_reference is not None and resp.external_reference.startswith("SIM-")
        assert resp.error_code is None


def test_responses_are_deterministic_for_identical_inputs():
    for adapter, payload in _VALID_SAMPLES:
        first = adapter.simulate(payload)
        second = adapter.simulate(payload)
        assert first.external_reference == second.external_reference
        assert first.result == second.result


def test_response_model_rejects_inconsistent_success_and_failure_shapes():
    now = datetime.now(timezone.utc)
    with pytest.raises(ValidationError):
        IntegrationResponse(
            success=True,
            integration_name="mock_erp_finance",
            operation="create_payment_instruction",
            external_reference=None,
            completed_at=now,
        )
    with pytest.raises(ValidationError):
        IntegrationResponse(
            success=False,
            integration_name="mock_erp_finance",
            operation="create_payment_instruction",
            external_reference="SIM-ERP-BAD",
            error_code="SIMULATED_CONNECTION_FAILURE",
            completed_at=now,
        )


def test_unapproved_request_status_and_spoofed_auth_fields_rejected():
    for adapter, base_payload in _VALID_SAMPLES:
        for bad_status in ("SUBMITTED", "VALIDATING", "NEEDS_INFO", "PENDING_APPROVAL", "REJECTED"):
            resp = adapter.simulate({**base_payload, "request_status": bad_status})
            assert resp.success is False
            assert resp.simulated is True
            assert resp.external_reference is None
            assert resp.error_code == IntegrationErrorCode.UNAUTHORIZED_REQUEST_STATE.value

        # Extra spoofed authorization fields are forbidden.
        for extra in ({"approved": True}, {"approver_id": "EMP-005"}, {"role": "finance_approver"}):
            resp = adapter.simulate({**base_payload, **extra})
            assert resp.success is False
            assert resp.external_reference is None
            assert resp.error_code == IntegrationErrorCode.INVALID_PAYLOAD.value


def test_no_adapter_exposes_real_network_imports_and_audit_actions_are_clearly_simulated():
    import app.integrations.base as base_mod
    import app.integrations.erp_mock as erp_mod
    import app.integrations.hr_mock as hr_mod
    import app.integrations.iam_mock as iam_mod
    import app.integrations.procurement_mock as proc_mod

    for mod in (base_mod, erp_mod, iam_mod, hr_mod, proc_mod):
        for forbidden in ("requests", "httpx", "urllib", "socket"):
            assert forbidden not in mod.__dict__

    assert AuditAction.INTEGRATION_SIMULATION_STARTED.value == "INTEGRATION_SIMULATION_STARTED"
    assert AuditAction.INTEGRATION_SIMULATION_SUCCEEDED.value == "INTEGRATION_SIMULATION_SUCCEEDED"
    assert AuditAction.INTEGRATION_SIMULATION_FAILED.value == "INTEGRATION_SIMULATION_FAILED"


def test_no_public_api_endpoint_exposes_direct_integration_execution():
    import app.main as main_module

    openapi = main_module.app.openapi()
    paths = set(openapi["paths"].keys())
    # No direct /integration execution endpoints may ever be exposed.
    # Stage 8 adds only the read-only GET /api/analytics/integrations endpoint,
    # which must require X-Employee-Id and expose no mutating methods.
    integration_paths = {p for p in paths if "integration" in p}
    assert integration_paths <= {"/api/analytics/integrations"}
    if "/api/analytics/integrations" in integration_paths:
        methods = openapi["paths"]["/api/analytics/integrations"]
        assert set(methods.keys()) == {"get"}
        params = methods["get"].get("parameters", [])
        assert any(p.get("in") == "header" and p.get("name", "").lower() == "x-employee-id" for p in params)
    # Stage 7's controlled /execute route requires X-Employee-Id and DB-backed approval.
    exec_path = "/api/requests/{request_id}/execute"
    if exec_path in paths:
        params = openapi["paths"][exec_path]["post"].get("parameters", [])
        assert any(p.get("in") == "header" and p.get("name", "").lower() == "x-employee-id" for p in params)


def test_failure_injection_is_deterministic_across_all_adapters():
    registry = get_default_registry()
    mode_to_code = {
        SimulatedFailureMode.CONNECTION_FAILURE: IntegrationErrorCode.SIMULATED_CONNECTION_FAILURE.value,
        SimulatedFailureMode.SERVICE_UNAVAILABLE: IntegrationErrorCode.SIMULATED_SERVICE_UNAVAILABLE.value,
        SimulatedFailureMode.EXTERNAL_REJECTION: IntegrationErrorCode.SIMULATED_EXTERNAL_REJECTION.value,
    }
    for adapter, payload in _VALID_SAMPLES:
        reg_adapter = registry.get_adapter(adapter.supported_category)
        for mode, expected_code in mode_to_code.items():
            resp = reg_adapter.simulate(payload, failure_mode=mode)
            assert resp.success is False
            assert resp.simulated is True
            assert resp.external_reference is None
            assert resp.error_code == expected_code
