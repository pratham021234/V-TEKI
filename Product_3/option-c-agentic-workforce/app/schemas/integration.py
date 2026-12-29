"""Typed Pydantic v2 contracts for Stage 6 mock enterprise integrations.

All payloads forbid extra fields (such as spoofed ``approved``, ``role``, or
``approver_id`` flags) and every response explicitly sets ``simulated=True``.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_/.:]{0,119}$")


class IntegrationErrorCode(str, Enum):
    """Structured error codes returned by mock enterprise integration adapters."""

    INVALID_PAYLOAD = "INVALID_PAYLOAD"
    MISSING_REQUIRED_FIELD = "MISSING_REQUIRED_FIELD"
    UNSUPPORTED_CATEGORY = "UNSUPPORTED_CATEGORY"
    UNAUTHORIZED_REQUEST_STATE = "UNAUTHORIZED_REQUEST_STATE"
    SIMULATED_CONNECTION_FAILURE = "SIMULATED_CONNECTION_FAILURE"
    SIMULATED_SERVICE_UNAVAILABLE = "SIMULATED_SERVICE_UNAVAILABLE"
    SIMULATED_EXTERNAL_REJECTION = "SIMULATED_EXTERNAL_REJECTION"


class SimulatedFailureMode(str, Enum):
    """Deterministic failure modes injectable only by tests or controlled demos."""

    NONE = "none"
    CONNECTION_FAILURE = "connection_failure"
    SERVICE_UNAVAILABLE = "service_unavailable"
    EXTERNAL_REJECTION = "external_rejection"


class IntegrationResponse(BaseModel):
    """Common typed response returned by every mock enterprise adapter."""

    model_config = ConfigDict(extra="forbid")

    success: bool
    integration_name: str = Field(..., min_length=1)
    operation: str = Field(..., min_length=1)
    external_reference: str | None = None
    result: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    simulated: Literal[True] = True
    completed_at: datetime

    @model_validator(mode="after")
    def _validate_outcome_invariants(self) -> "IntegrationResponse":
        if self.success:
            if not self.external_reference or not self.external_reference.strip():
                raise ValueError("Successful integration responses must include external_reference.")
            if self.error_code is not None:
                raise ValueError("Successful integration responses cannot include error_code.")
        else:
            if self.external_reference is not None:
                raise ValueError("Failed integration responses must not include external_reference.")
            if not self.error_code or not self.error_code.strip():
                raise ValueError("Failed integration responses must include error_code.")
        return self


def _clean_required_text(value: str | None, field_name: str) -> str:
    if value is None or not str(value).strip():
        raise ValueError(f"{field_name} is required and cannot be empty.")
    return str(value).strip()


def _clean_safe_identifier(value: str | None, field_name: str) -> str:
    cleaned = _clean_required_text(value, field_name)
    if not _SAFE_ID_RE.match(cleaned):
        raise ValueError(f"{field_name} contains invalid characters: '{cleaned}'.")
    return cleaned


class _BaseAdapterPayload(BaseModel):
    """Shared strict base payload forbidding authorization-override fields."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., min_length=1, max_length=64)
    request_status: str | None = Field(
        default=None,
        description=(
            "Optional persisted workflow status context. When supplied, any value "
            "other than 'APPROVED' is rejected as UNAUTHORIZED_REQUEST_STATE. "
            "NOTE: Passing 'APPROVED' here does NOT replace Stage 7 DB verification."
        ),
    )

    @field_validator("request_id")
    @classmethod
    def _validate_request_id(cls, value: str) -> str:
        return _clean_safe_identifier(value, "request_id")


class ErpPaymentPayload(_BaseAdapterPayload):
    """Validated input contract for the mock ERP / Finance adapter."""

    invoice_number: str
    payee_name: str
    amount: Decimal
    currency: str

    @field_validator("invoice_number")
    @classmethod
    def _validate_invoice_number(cls, value: str) -> str:
        return _clean_safe_identifier(value, "invoice_number")

    @field_validator("payee_name")
    @classmethod
    def _validate_payee_name(cls, value: str) -> str:
        return _clean_required_text(value, "payee_name")

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        cleaned = _clean_required_text(value, "currency").upper()
        if cleaned != "IDR":
            raise ValueError(f"Unsupported currency '{cleaned}'. Only 'IDR' is supported.")
        return cleaned

    @field_validator("amount", mode="before")
    @classmethod
    def _validate_amount(cls, value: Any) -> Decimal:
        if isinstance(value, bool) or isinstance(value, float):
            raise ValueError("amount must be a Decimal or exact decimal string, not bool/float.")
        if isinstance(value, Decimal):
            amount = value
        elif isinstance(value, int):
            amount = Decimal(value)
        elif isinstance(value, str):
            stripped = value.strip()
            if not re.fullmatch(r"\d+(?:\.\d{1,2})?", stripped):
                raise ValueError(
                    f"amount must be a normalized non-ambiguous decimal string, got '{value}'."
                )
            amount = Decimal(stripped)
        else:
            raise ValueError(f"Unsupported amount type: {type(value).__name__}.")

        if not amount.is_finite() or amount <= Decimal("0"):
            raise ValueError("amount must be strictly greater than zero.")
        if amount > Decimal("9999999999999999.99"):
            raise ValueError("amount exceeds Numeric(18, 2) precision limit.")
        return amount.quantize(Decimal("0.01"))


class IamProvisionPayload(_BaseAdapterPayload):
    """Validated input contract for the mock Identity / Access Management adapter."""

    employee_id: str
    target_system: str
    requested_access_level: str
    justification: str | None = None

    @field_validator("employee_id")
    @classmethod
    def _validate_employee_id(cls, value: str) -> str:
        return _clean_safe_identifier(value, "employee_id")

    @field_validator("target_system")
    @classmethod
    def _validate_target_system(cls, value: str) -> str:
        return _clean_required_text(value, "target_system")

    @field_validator("requested_access_level")
    @classmethod
    def _validate_access_level(cls, value: str) -> str:
        return _clean_required_text(value, "requested_access_level")

    @field_validator("justification")
    @classmethod
    def _clean_justification(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class HrLeavePayload(_BaseAdapterPayload):
    """Validated input contract for the mock HR Management leave adapter."""

    employee_id: str
    start_date: date
    end_date: date
    duration_days: int = Field(..., gt=0)
    leave_type: str | None = None

    @field_validator("employee_id")
    @classmethod
    def _validate_employee_id(cls, value: str) -> str:
        return _clean_safe_identifier(value, "employee_id")

    @field_validator("leave_type")
    @classmethod
    def _clean_leave_type(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @model_validator(mode="after")
    def _validate_date_range(self) -> "HrLeavePayload":
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date.")
        return self


class ProcurementOrderPayload(_BaseAdapterPayload):
    """Validated input contract for the mock Procurement / Asset Management adapter."""

    employee_id: str
    equipment_description: str
    quantity: int = Field(..., ge=1)
    specifications: list[str] = Field(default_factory=list)
    justification: str | None = None

    @field_validator("employee_id")
    @classmethod
    def _validate_employee_id(cls, value: str) -> str:
        return _clean_safe_identifier(value, "employee_id")

    @field_validator("equipment_description")
    @classmethod
    def _validate_description(cls, value: str) -> str:
        return _clean_required_text(value, "equipment_description")

    @field_validator("justification")
    @classmethod
    def _clean_justification(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None
