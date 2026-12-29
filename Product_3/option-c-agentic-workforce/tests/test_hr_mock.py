"""Stage 6 unit tests for the deterministic mock HR Management leave adapter."""

from __future__ import annotations

from datetime import date

from app.integrations.hr_mock import HrMockAdapter
from app.schemas.integration import IntegrationErrorCode, SimulatedFailureMode


def _valid_payload(**overrides):
    base = {
        "request_id": "REQ-2026-30001",
        "employee_id": "EMP-002",
        "start_date": date(2027, 1, 5),
        "end_date": date(2027, 1, 7),
        "duration_days": 3,
        "leave_type": "annual",
        "request_status": "APPROVED",
    }
    base.update(overrides)
    return base


def test_hr_valid_leave_request_succeeds_without_real_hr_change():
    adapter = HrMockAdapter()
    resp = adapter.simulate(_valid_payload())
    assert resp.success is True
    assert resp.simulated is True
    assert resp.integration_name == "mock_hr_leave"
    assert resp.operation == "register_approved_leave"
    assert resp.external_reference.startswith("SIM-HR-")
    assert resp.result["duration_days"] == 3
    assert resp.result["real_hr_record_modified"] is False


def test_hr_missing_dates_rejected():
    adapter = HrMockAdapter()
    for field in ("start_date", "end_date", "employee_id", "duration_days"):
        payload = _valid_payload()
        payload.pop(field)
        resp = adapter.simulate(payload)
        assert resp.success is False
        assert resp.external_reference is None
        assert resp.error_code == IntegrationErrorCode.MISSING_REQUIRED_FIELD.value


def test_hr_end_before_start_and_invalid_duration_rejected():
    adapter = HrMockAdapter()
    r_dates = adapter.simulate(_valid_payload(start_date=date(2027, 1, 10), end_date=date(2027, 1, 5)))
    assert r_dates.success is False
    assert r_dates.error_code == IntegrationErrorCode.INVALID_PAYLOAD.value

    for bad_days in (0, -2):
        r_dur = adapter.simulate(_valid_payload(duration_days=bad_days))
        assert r_dur.success is False
        assert r_dur.error_code == IntegrationErrorCode.INVALID_PAYLOAD.value


def test_hr_simulated_failure_injection():
    adapter = HrMockAdapter()
    resp = adapter.simulate(_valid_payload(), failure_mode=SimulatedFailureMode.CONNECTION_FAILURE)
    assert resp.success is False
    assert resp.simulated is True
    assert resp.external_reference is None
    assert resp.error_code == IntegrationErrorCode.SIMULATED_CONNECTION_FAILURE.value
