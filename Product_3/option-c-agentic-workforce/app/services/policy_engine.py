"""Deterministic, explainable policy engine for WorkFlowGuard (Stage 4).

CRITICAL SECURITY BOUNDARY:
This service evaluates validated request metadata against ``approval_policy.yaml``
and determines WHICH role is required to approve a request. It NEVER reads raw
unstructured request text for authorization, NEVER approves or rejects requests,
and NEVER executes downstream actions.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from enum import Enum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.config import get_settings
from app.core.states import EMPLOYEE_ROLES, RequestCategory, WorkflowState


class PolicyConfigurationError(Exception):
    """Raised when ``approval_policy.yaml`` is missing, malformed, or unsafe."""

    status_code: int = 500
    error_code: str = "policy_configuration_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PolicyDecisionStatus(str, Enum):
    """Canonical outcomes of deterministic policy evaluation.

    NOTE: ``APPROVED`` is intentionally NOT a valid policy decision value;
    policy evaluation only routes requests to eligible human approvers.
    """

    ROUTED = "ROUTED"
    BLOCKED = "BLOCKED"
    NO_MATCH = "NO_MATCH"
    NO_ELIGIBLE_APPROVER = "NO_ELIGIBLE_APPROVER"


class InvoiceManagerTier(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rule_id: str = Field(..., min_length=1)
    max_amount: Decimal
    inclusive: bool = True
    approver_role: str

    @field_validator("max_amount", mode="before")
    @classmethod
    def _parse_amount(cls, value: Any) -> Decimal:
        if isinstance(value, bool):
            raise ValueError("max_amount must be numeric, not boolean.")
        try:
            amount = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError(f"max_amount must be a valid decimal number: {value!r}") from exc
        if amount < Decimal("0"):
            raise ValueError("max_amount must be non-negative.")
        return amount

    @field_validator("approver_role")
    @classmethod
    def _validate_role(cls, value: str) -> str:
        role = value.strip()
        if role not in EMPLOYEE_ROLES:
            raise ValueError(f"Unknown approver_role '{role}'. Allowed: {EMPLOYEE_ROLES}.")
        return role


class InvoiceFinanceTier(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rule_id: str = Field(..., min_length=1)
    above_amount: Decimal
    inclusive: bool = False
    approver_role: str

    @field_validator("above_amount", mode="before")
    @classmethod
    def _parse_amount(cls, value: Any) -> Decimal:
        if isinstance(value, bool):
            raise ValueError("above_amount must be numeric, not boolean.")
        try:
            amount = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError(f"above_amount must be a valid decimal number: {value!r}") from exc
        if amount < Decimal("0"):
            raise ValueError("above_amount must be non-negative.")
        return amount

    @field_validator("approver_role")
    @classmethod
    def _validate_role(cls, value: str) -> str:
        role = value.strip()
        if role not in EMPLOYEE_ROLES:
            raise ValueError(f"Unknown approver_role '{role}'. Allowed: {EMPLOYEE_ROLES}.")
        return role


class InvoicePolicyRule(BaseModel):
    model_config = ConfigDict(extra="ignore")

    description: str = ""
    currency: str = Field(..., min_length=3, max_length=10)
    manager_approval: InvoiceManagerTier
    finance_approval: InvoiceFinanceTier

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        curr = value.strip().upper()
        if curr != "IDR":
            raise ValueError(f"Unsupported invoice policy currency '{curr}'. Expected 'IDR'.")
        return curr

    @model_validator(mode="after")
    def _validate_thresholds_contiguous(self) -> "InvoicePolicyRule":
        if self.manager_approval.max_amount != self.finance_approval.above_amount:
            raise ValueError(
                "Invoice policy threshold gap or overlap detected: "
                f"manager_approval.max_amount ({self.manager_approval.max_amount}) must equal "
                f"finance_approval.above_amount ({self.finance_approval.above_amount})."
            )
        if not self.manager_approval.inclusive or self.finance_approval.inclusive:
            raise ValueError(
                "Manager tier must be inclusive (<=) and finance tier must be exclusive (>)."
            )
        return self


class SimpleCategoryRule(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rule_id: str = Field(..., min_length=1)
    description: str = ""
    approver_role: str
    requires_approval: bool = True

    @field_validator("approver_role")
    @classmethod
    def _validate_role(cls, value: str) -> str:
        role = value.strip()
        if role not in EMPLOYEE_ROLES:
            raise ValueError(f"Unknown approver_role '{role}'. Allowed: {EMPLOYEE_ROLES}.")
        return role

    @model_validator(mode="after")
    def _require_approval(self) -> "SimpleCategoryRule":
        if not self.requires_approval:
            raise ValueError(
                f"Rule '{self.rule_id}' cannot disable human approval for consequential actions."
            )
        return self


class FallbackPolicyRule(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rule_id: str = Field(..., min_length=1)
    incomplete_or_ambiguous_status: str = WorkflowState.NEEDS_INFO.value
    unknown_category_approver_role: str = "manual_review"


class PolicyRules(BaseModel):
    model_config = ConfigDict(extra="ignore")

    invoice: InvoicePolicyRule
    system_access: SimpleCategoryRule
    leave: SimpleCategoryRule
    equipment: SimpleCategoryRule
    fallback: FallbackPolicyRule

    @model_validator(mode="after")
    def _validate_unique_rule_ids(self) -> "PolicyRules":
        rule_ids = [
            self.invoice.manager_approval.rule_id,
            self.invoice.finance_approval.rule_id,
            self.system_access.rule_id,
            self.leave.rule_id,
            self.equipment.rule_id,
            self.fallback.rule_id,
        ]
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError(f"Policy rule identifiers must be unique; got: {rule_ids}")
        return self


class PolicySecurityConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    self_approval_allowed: bool
    consequential_actions_require_approval: bool
    request_text_can_override_policy: bool
    incomplete_or_ambiguous_requires_review: bool
    trust_client_supplied_role: bool

    @model_validator(mode="after")
    def _enforce_safe_defaults(self) -> "PolicySecurityConfig":
        if self.self_approval_allowed:
            raise ValueError("Unsafe policy: self_approval_allowed must be false.")
        if not self.consequential_actions_require_approval:
            raise ValueError(
                "Unsafe policy: consequential_actions_require_approval must be true."
            )
        if self.request_text_can_override_policy:
            raise ValueError("Unsafe policy: request_text_can_override_policy must be false.")
        if self.trust_client_supplied_role:
            raise ValueError("Unsafe policy: trust_client_supplied_role must be false.")
        return self


class ValidatedPolicy(BaseModel):
    """Fully validated policy configuration loaded from YAML."""

    model_config = ConfigDict(extra="ignore")

    policy_id: str = Field(..., min_length=1)
    policy_version: str = Field(..., min_length=1)
    effective_date: str | None = None
    environment: str = "synthetic_assessment"
    description: str = ""
    rules: PolicyRules
    security: PolicySecurityConfig


class PolicyEvaluationResult(BaseModel):
    """Explainable output produced by ``evaluate_policy`` (before approver assignment)."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    policy_id: str
    policy_version: str
    decision: PolicyDecisionStatus
    request_category: str | None = None
    request_amount: Decimal | None = None
    currency: str | None = None
    required_approver_role: str | None = None
    rule_matched: str | None = None
    decision_reason: str
    routing_status: str
    requires_human_intervention: bool
    decision_context: dict[str, Any] = Field(default_factory=dict)
    evaluated_at: datetime


def load_and_validate_policy(policy_path: Path | None = None) -> ValidatedPolicy:
    """Load and strictly validate ``approval_policy.yaml``. Fails closed on error."""
    target = policy_path or get_settings().approval_policy_path
    if not target.is_file():
        raise PolicyConfigurationError(f"Approval policy file not found: {target}")

    try:
        raw_data = yaml.safe_load(target.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise PolicyConfigurationError(f"Malformed YAML in approval policy '{target}': {exc}") from exc

    if not isinstance(raw_data, dict):
        raise PolicyConfigurationError(
            f"Approval policy file must contain a YAML mapping: {target}"
        )

    try:
        return ValidatedPolicy.model_validate(raw_data)
    except Exception as exc:
        raise PolicyConfigurationError(
            f"Invalid approval policy configuration in '{target}': {exc}"
        ) from exc


def _build_decision_context(category: str | None, extracted_data: dict[str, Any]) -> dict[str, Any]:
    if category == RequestCategory.INVOICE.value:
        return {
            "invoice_number": extracted_data.get("invoice_number"),
            "supplier_name": extracted_data.get("supplier_name"),
            "amount_text": extracted_data.get("amount_text"),
            "currency": extracted_data.get("currency"),
        }
    if category == RequestCategory.SYSTEM_ACCESS.value:
        return {
            "system_name": extracted_data.get("system_name"),
            "requested_access_level": extracted_data.get("requested_access_level"),
            "employee_id": extracted_data.get("employee_id"),
            "auto_privilege_granted": False,
        }
    if category == RequestCategory.LEAVE.value:
        return {
            "leave_start_date": extracted_data.get("leave_start_date"),
            "leave_end_date": extracted_data.get("leave_end_date"),
            "leave_duration": extracted_data.get("leave_duration"),
            "leave_type": extracted_data.get("leave_type"),
        }
    if category == RequestCategory.EQUIPMENT.value:
        return {
            "equipment_type": extracted_data.get("equipment_type"),
            "quantity": extracted_data.get("quantity"),
            "specifications": extracted_data.get("specifications", []),
            "business_justification": extracted_data.get("business_justification"),
        }
    return {}


def evaluate_policy(
    *,
    request_id: str,
    category: str | None,
    request_status: str,
    extraction_amount: Decimal | None,
    extraction_currency: str | None,
    extraction_requires_review: bool,
    missing_fields: list[str],
    extracted_data: dict[str, Any],
    policy: ValidatedPolicy | None = None,
) -> PolicyEvaluationResult:
    """Deterministically evaluate a validated request against company policy.

    Notice this function intentionally does NOT accept ``original_text`` so
    user-supplied prompt-injection text cannot affect policy evaluation.
    """
    active_policy = policy or load_and_validate_policy()
    evaluated_at = datetime.now(timezone.utc)
    context = _build_decision_context(category, extracted_data)

    def _blocked(
        reason: str,
        *,
        status: PolicyDecisionStatus = PolicyDecisionStatus.BLOCKED,
        rule_matched: str | None = None,
        amount: Decimal | None = None,
        currency: str | None = None,
    ) -> PolicyEvaluationResult:
        return PolicyEvaluationResult(
            request_id=request_id,
            policy_id=active_policy.policy_id,
            policy_version=active_policy.policy_version,
            decision=status,
            request_category=category,
            request_amount=amount,
            currency=currency,
            required_approver_role=None,
            rule_matched=rule_matched,
            decision_reason=reason,
            routing_status=status.value,
            requires_human_intervention=True,
            decision_context=context,
            evaluated_at=evaluated_at,
        )

    # Reject unknown categories immediately (never route arbitrarily).
    if not category or category == RequestCategory.UNKNOWN.value:
        return _blocked(
            "Request category is unknown or unclassified and cannot be routed automatically.",
            status=PolicyDecisionStatus.NO_MATCH,
            rule_matched=active_policy.rules.fallback.rule_id,
        )

    # Reject incomplete, ambiguous, or NEEDS_INFO requests.
    if request_status == WorkflowState.NEEDS_INFO.value:
        detail = f" Missing fields: {', '.join(missing_fields)}." if missing_fields else ""
        return _blocked(
            f"Request is in NEEDS_INFO status and requires clarification before policy routing.{detail}",
            rule_matched=active_policy.rules.fallback.rule_id,
        )

    if extraction_requires_review or missing_fields:
        detail = f" Missing fields: {', '.join(missing_fields)}." if missing_fields else ""
        return _blocked(
            f"Extraction is incomplete or flagged for review; policy routing is blocked.{detail}",
            rule_matched=active_policy.rules.fallback.rule_id,
        )

    # Rule A — Invoice payment (IDR threshold evaluation).
    if category == RequestCategory.INVOICE.value:
        inv_rule = active_policy.rules.invoice
        norm_meta = extracted_data.get("monetary_normalization") or {}
        if norm_meta.get("status") != "NORMALIZED":
            return _blocked(
                "Invoice monetary normalization has not succeeded; refusing to route.",
                rule_matched=active_policy.rules.fallback.rule_id,
                currency=extraction_currency,
            )
        if extraction_amount is None:
            return _blocked(
                "Invoice lacks a normalized numeric amount; refusing to route.",
                rule_matched=active_policy.rules.fallback.rule_id,
                currency=extraction_currency,
            )
        if extraction_amount <= Decimal("0"):
            return _blocked(
                "Invoice amount must be greater than zero.",
                rule_matched=active_policy.rules.fallback.rule_id,
                amount=extraction_amount,
                currency=extraction_currency,
            )
        if extraction_currency != inv_rule.currency:
            return _blocked(
                f"Invoice currency '{extraction_currency}' does not match policy currency '{inv_rule.currency}'.",
                rule_matched=active_policy.rules.fallback.rule_id,
                amount=extraction_amount,
                currency=extraction_currency,
            )

        threshold = inv_rule.manager_approval.max_amount
        if extraction_amount <= threshold:
            return PolicyEvaluationResult(
                request_id=request_id,
                policy_id=active_policy.policy_id,
                policy_version=active_policy.policy_version,
                decision=PolicyDecisionStatus.ROUTED,
                request_category=category,
                request_amount=extraction_amount.quantize(Decimal("0.01")),
                currency=inv_rule.currency,
                required_approver_role=inv_rule.manager_approval.approver_role,
                rule_matched=inv_rule.manager_approval.rule_id,
                decision_reason=(
                    f"Invoice amount ({inv_rule.currency} {extraction_amount:,.2f}) is at or below "
                    f"the configured {inv_rule.currency} {threshold:,.0f} manager threshold."
                ),
                routing_status="ELIGIBLE_FOR_ROUTING",
                requires_human_intervention=False,
                decision_context=context,
                evaluated_at=evaluated_at,
            )

        return PolicyEvaluationResult(
            request_id=request_id,
            policy_id=active_policy.policy_id,
            policy_version=active_policy.policy_version,
            decision=PolicyDecisionStatus.ROUTED,
            request_category=category,
            request_amount=extraction_amount.quantize(Decimal("0.01")),
            currency=inv_rule.currency,
            required_approver_role=inv_rule.finance_approval.approver_role,
            rule_matched=inv_rule.finance_approval.rule_id,
            decision_reason=(
                f"Invoice amount ({inv_rule.currency} {extraction_amount:,.2f}) exceeds "
                f"the configured {inv_rule.currency} {threshold:,.0f} manager threshold."
            ),
            routing_status="ELIGIBLE_FOR_ROUTING",
            requires_human_intervention=False,
            decision_context=context,
            evaluated_at=evaluated_at,
        )

    # Rule B — System access.
    if category == RequestCategory.SYSTEM_ACCESS.value:
        rule = active_policy.rules.system_access
        if not extracted_data.get("system_name"):
            return _blocked(
                "System access request is missing target system_name; cannot route.",
                rule_matched=active_policy.rules.fallback.rule_id,
            )
        access_level = extracted_data.get("requested_access_level") or "unspecified"
        return PolicyEvaluationResult(
            request_id=request_id,
            policy_id=active_policy.policy_id,
            policy_version=active_policy.policy_version,
            decision=PolicyDecisionStatus.ROUTED,
            request_category=category,
            required_approver_role=rule.approver_role,
            rule_matched=rule.rule_id,
            decision_reason=(
                f"System access request for '{extracted_data.get('system_name')}' "
                f"(level: {access_level}) requires authorized IT Admin approval. "
                "No privileges are granted automatically."
            ),
            routing_status="ELIGIBLE_FOR_ROUTING",
            requires_human_intervention=False,
            decision_context=context,
            evaluated_at=evaluated_at,
        )

    # Rule C — Leave.
    if category == RequestCategory.LEAVE.value:
        rule = active_policy.rules.leave
        if not extracted_data.get("leave_start_date") or not extracted_data.get("leave_duration"):
            return _blocked(
                "Leave request lacks complete validated dates or duration; cannot route.",
                rule_matched=active_policy.rules.fallback.rule_id,
            )
        return PolicyEvaluationResult(
            request_id=request_id,
            policy_id=active_policy.policy_id,
            policy_version=active_policy.policy_version,
            decision=PolicyDecisionStatus.ROUTED,
            request_category=category,
            required_approver_role=rule.approver_role,
            rule_matched=rule.rule_id,
            decision_reason=(
                "Validated leave request requires direct manager approval per company policy."
            ),
            routing_status="ELIGIBLE_FOR_ROUTING",
            requires_human_intervention=False,
            decision_context=context,
            evaluated_at=evaluated_at,
        )

    # Rule D — Equipment.
    if category == RequestCategory.EQUIPMENT.value:
        rule = active_policy.rules.equipment
        if not extracted_data.get("equipment_type"):
            return _blocked(
                "Equipment request is missing a specific equipment_type; cannot route.",
                rule_matched=active_policy.rules.fallback.rule_id,
            )
        return PolicyEvaluationResult(
            request_id=request_id,
            policy_id=active_policy.policy_id,
            policy_version=active_policy.policy_version,
            decision=PolicyDecisionStatus.ROUTED,
            request_category=category,
            required_approver_role=rule.approver_role,
            rule_matched=rule.rule_id,
            decision_reason=(
                f"Equipment request for '{extracted_data.get('equipment_type')}' "
                "requires direct manager approval per company policy."
            ),
            routing_status="ELIGIBLE_FOR_ROUTING",
            requires_human_intervention=False,
            decision_context=context,
            evaluated_at=evaluated_at,
        )

    return _blocked(
        f"No active policy rule matches category '{category}'.",
        status=PolicyDecisionStatus.NO_MATCH,
        rule_matched=active_policy.rules.fallback.rule_id,
    )
