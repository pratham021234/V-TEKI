"""Deterministic mock Identity / Access Management adapter."""

from __future__ import annotations

from pydantic import BaseModel

from app.core.states import RequestCategory
from app.integrations.base import BaseMockIntegration
from app.schemas.integration import IamProvisionPayload


class IamMockAdapter(BaseMockIntegration):
    """Simulates provisioning a requested system role without touching real IdPs."""

    integration_name = "mock_iam_access"
    supported_category = RequestCategory.SYSTEM_ACCESS
    operation_name = "provision_system_role"
    reference_prefix = "SIM-IAM"
    payload_model = IamProvisionPayload

    def _build_simulation_result(self, validated: BaseModel) -> dict[str, object]:
        assert isinstance(validated, IamProvisionPayload)
        return {
            "category": self.supported_category.value,
            "request_id": validated.request_id,
            "employee_id": validated.employee_id,
            "target_system": validated.target_system,
            "requested_access_level": validated.requested_access_level,
            "justification": validated.justification,
            "provisioning_status": "SIMULATED_ROLE_PROVISIONED",
            "real_account_modified": False,
        }
