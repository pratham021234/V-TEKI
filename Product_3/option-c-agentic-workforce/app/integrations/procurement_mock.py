"""Deterministic mock Procurement / Asset Management adapter."""

from __future__ import annotations

from pydantic import BaseModel

from app.core.states import RequestCategory
from app.integrations.base import BaseMockIntegration
from app.schemas.integration import ProcurementOrderPayload


class ProcurementMockAdapter(BaseMockIntegration):
    """Simulates creating an equipment procurement request without placing real orders."""

    integration_name = "mock_procurement_assets"
    supported_category = RequestCategory.EQUIPMENT
    operation_name = "create_equipment_request"
    reference_prefix = "SIM-PROC"
    payload_model = ProcurementOrderPayload

    def _build_simulation_result(self, validated: BaseModel) -> dict[str, object]:
        assert isinstance(validated, ProcurementOrderPayload)
        return {
            "category": self.supported_category.value,
            "request_id": validated.request_id,
            "employee_id": validated.employee_id,
            "equipment_description": validated.equipment_description,
            "quantity": validated.quantity,
            "specifications": list(validated.specifications),
            "justification": validated.justification,
            "order_status": "SIMULATED_PROCUREMENT_REQUEST_CREATED",
            "real_order_placed": False,
        }
