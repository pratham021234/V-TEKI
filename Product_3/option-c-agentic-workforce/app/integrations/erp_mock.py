"""Deterministic mock ERP / Finance adapter for simulated invoice payment instructions."""

from __future__ import annotations

from pydantic import BaseModel

from app.core.states import RequestCategory
from app.integrations.base import BaseMockIntegration
from app.schemas.integration import ErpPaymentPayload


class ErpMockAdapter(BaseMockIntegration):
    """Simulates creating an ERP invoice payment instruction without transferring funds."""

    integration_name = "mock_erp_finance"
    supported_category = RequestCategory.INVOICE
    operation_name = "create_payment_instruction"
    reference_prefix = "SIM-ERP"
    payload_model = ErpPaymentPayload

    def _build_simulation_result(self, validated: BaseModel) -> dict[str, object]:
        assert isinstance(validated, ErpPaymentPayload)
        return {
            "category": self.supported_category.value,
            "request_id": validated.request_id,
            "invoice_number": validated.invoice_number,
            "payee_name": validated.payee_name,
            "amount": f"{validated.amount:.2f}",
            "currency": validated.currency,
            "payment_status": "SIMULATED_INSTRUCTION_CREATED",
            "funds_transferred": False,
        }
