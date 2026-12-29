"""Deterministic mock HR Management adapter for approved leave registration."""

from __future__ import annotations

from pydantic import BaseModel

from app.core.states import RequestCategory
from app.integrations.base import BaseMockIntegration
from app.schemas.integration import HrLeavePayload


class HrMockAdapter(BaseMockIntegration):
    """Simulates registering an approved leave request without altering real HR records."""

    integration_name = "mock_hr_leave"
    supported_category = RequestCategory.LEAVE
    operation_name = "register_approved_leave"
    reference_prefix = "SIM-HR"
    payload_model = HrLeavePayload

    def _build_simulation_result(self, validated: BaseModel) -> dict[str, object]:
        assert isinstance(validated, HrLeavePayload)
        return {
            "category": self.supported_category.value,
            "request_id": validated.request_id,
            "employee_id": validated.employee_id,
            "leave_type": validated.leave_type or "unspecified",
            "start_date": validated.start_date.isoformat(),
            "end_date": validated.end_date.isoformat(),
            "duration_days": validated.duration_days,
            "registration_status": "SIMULATED_LEAVE_REGISTERED",
            "real_hr_record_modified": False,
        }
