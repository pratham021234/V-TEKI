"""Abstract base interface for deterministic mock enterprise integration adapters.

IMPORTANT:
- Adapters simulate enterprise target systems strictly in memory with zero
  network calls, zero real financial/IAM/HR/procurement side effects, and zero
  randomness.
- Adapters do NOT grant authorization or mutate database workflow states.
  Stage 7's execution orchestrator will verify database-backed approval state
  before invoking any adapter.
"""

from __future__ import annotations

import hashlib
import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.states import RequestCategory, WorkflowState
from app.schemas.integration import (
    IntegrationErrorCode,
    IntegrationResponse,
    SimulatedFailureMode,
)

logger = logging.getLogger(__name__)

_FAILURE_MODE_MAP: dict[SimulatedFailureMode, tuple[IntegrationErrorCode, str]] = {
    SimulatedFailureMode.CONNECTION_FAILURE: (
        IntegrationErrorCode.SIMULATED_CONNECTION_FAILURE,
        "Simulated connection failure while contacting the mock enterprise system.",
    ),
    SimulatedFailureMode.SERVICE_UNAVAILABLE: (
        IntegrationErrorCode.SIMULATED_SERVICE_UNAVAILABLE,
        "Simulated service unavailable response from the mock enterprise system.",
    ),
    SimulatedFailureMode.EXTERNAL_REJECTION: (
        IntegrationErrorCode.SIMULATED_EXTERNAL_REJECTION,
        "Simulated rejection returned by the mock enterprise system.",
    ),
}


def build_deterministic_reference(prefix: str, payload_data: dict[str, Any]) -> str:
    """Create a repeatable simulated external reference from canonical payload data."""
    canonical = json.dumps(
        payload_data,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:10].upper()
    return f"{prefix}-{digest}"


class BaseMockIntegration(ABC):
    """Shared contract implemented by all four Stage 6 mock enterprise adapters."""

    integration_name: str
    supported_category: RequestCategory
    operation_name: str
    reference_prefix: str
    payload_model: type[BaseModel]

    def __init__(
        self,
        *,
        failure_mode: SimulatedFailureMode | str = SimulatedFailureMode.NONE,
    ) -> None:
        self.failure_mode = self._parse_failure_mode(failure_mode)

    @staticmethod
    def _parse_failure_mode(mode: SimulatedFailureMode | str | None) -> SimulatedFailureMode:
        if mode is None:
            return SimulatedFailureMode.NONE
        if isinstance(mode, SimulatedFailureMode):
            return mode
        return SimulatedFailureMode(str(mode).strip().lower())

    def _error_response(
        self,
        *,
        error_code: IntegrationErrorCode,
        error_message: str,
        result: dict[str, Any] | None = None,
    ) -> IntegrationResponse:
        return IntegrationResponse(
            success=False,
            integration_name=self.integration_name,
            operation=self.operation_name,
            external_reference=None,
            result=result or {},
            error_code=error_code.value,
            error_message=error_message,
            simulated=True,
            completed_at=datetime.now(timezone.utc),
        )

    def validate_payload(
        self,
        payload: dict[str, Any] | BaseModel,
    ) -> tuple[BaseModel | None, IntegrationResponse | None]:
        """Validate raw or typed payload strictly against ``self.payload_model``."""
        try:
            if isinstance(payload, self.payload_model):
                validated = payload
            elif isinstance(payload, BaseModel):
                validated = self.payload_model.model_validate(payload.model_dump())
            elif isinstance(payload, dict):
                validated = self.payload_model.model_validate(payload)
            else:
                return None, self._error_response(
                    error_code=IntegrationErrorCode.INVALID_PAYLOAD,
                    error_message=(
                        f"Expected dict or {self.payload_model.__name__}, "
                        f"got {type(payload).__name__}."
                    ),
                )
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {}
            err_type = str(first_err.get("type", ""))
            loc = ".".join(str(part) for part in first_err.get("loc", ()))
            msg = str(first_err.get("msg", "Payload validation failed."))
            code = (
                IntegrationErrorCode.MISSING_REQUIRED_FIELD
                if err_type == "missing" or "required" in msg.lower()
                else IntegrationErrorCode.INVALID_PAYLOAD
            )
            detail = f"{loc}: {msg}" if loc else msg
            return None, self._error_response(
                error_code=code,
                error_message=detail,
            )

        # Reject explicitly non-approved workflow states if context includes request_status.
        req_status = getattr(validated, "request_status", None)
        if req_status is not None and req_status != WorkflowState.APPROVED.value:
            return None, self._error_response(
                error_code=IntegrationErrorCode.UNAUTHORIZED_REQUEST_STATE,
                error_message=(
                    f"Cannot simulate integration for request status '{req_status}'. "
                    "Only 'APPROVED' requests may proceed."
                ),
            )

        return validated, None

    @abstractmethod
    def _build_simulation_result(self, validated: BaseModel) -> dict[str, Any]:
        """Return deterministic non-sensitive simulated operation metadata."""

    def simulate(
        self,
        payload: dict[str, Any] | BaseModel,
        *,
        failure_mode: SimulatedFailureMode | str | None = None,
    ) -> IntegrationResponse:
        """Validate input and execute a deterministic, strictly simulated operation."""
        validated, err_response = self.validate_payload(payload)
        if err_response is not None or validated is None:
            logger.warning(
                "integration_simulation_failed integration=%s category=%s operation=%s simulated=True error_code=%s",
                self.integration_name,
                self.supported_category.value,
                self.operation_name,
                err_response.error_code if err_response else "INVALID_PAYLOAD",
            )
            return err_response or self._error_response(
                error_code=IntegrationErrorCode.INVALID_PAYLOAD,
                error_message="Payload validation failed.",
            )

        req_id = getattr(validated, "request_id", None)
        active_failure = (
            self._parse_failure_mode(failure_mode)
            if failure_mode is not None
            else self.failure_mode
        )
        if active_failure != SimulatedFailureMode.NONE:
            err_code, err_msg = _FAILURE_MODE_MAP[active_failure]
            logger.warning(
                "integration_simulation_failed integration=%s category=%s operation=%s request_id=%s simulated=True error_code=%s",
                self.integration_name,
                self.supported_category.value,
                self.operation_name,
                req_id,
                err_code.value,
            )
            return self._error_response(
                error_code=err_code,
                error_message=err_msg,
                result={
                    "category": self.supported_category.value,
                    "request_id": req_id,
                    "failure_mode": active_failure.value,
                },
            )

        sim_result = self._build_simulation_result(validated)
        ext_ref = build_deterministic_reference(
            self.reference_prefix,
            {
                "integration": self.integration_name,
                "operation": self.operation_name,
                **validated.model_dump(mode="json"),
            },
        )
        logger.info(
            "integration_simulation_succeeded integration=%s category=%s operation=%s request_id=%s simulated=True external_reference=%s",
            self.integration_name,
            self.supported_category.value,
            self.operation_name,
            req_id,
            ext_ref,
        )
        return IntegrationResponse(
            success=True,
            integration_name=self.integration_name,
            operation=self.operation_name,
            external_reference=ext_ref,
            result=sim_result,
            error_code=None,
            error_message=None,
            simulated=True,
            completed_at=datetime.now(timezone.utc),
        )
