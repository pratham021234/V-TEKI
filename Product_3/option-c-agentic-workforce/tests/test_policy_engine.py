"""Stage 4 unit tests for deterministic policy evaluation and config validation."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.core.states import WorkflowState
from app.services.policy_engine import (
    PolicyConfigurationError,
    PolicyDecisionStatus,
    evaluate_policy,
    load_and_validate_policy,
)


def _eval_invoice(amount: Decimal | None, *, currency: str | None = "IDR", norm_status: str = "NORMALIZED", status: str = WorkflowState.VALIDATING.value, requires_review: bool = False, missing_fields: list[str] | None = None):
    return evaluate_policy(
        request_id="REQ-TEST-INV",
        category="invoice",
        request_status=status,
        extraction_amount=amount,
        extraction_currency=currency,
        extraction_requires_review=requires_review,
        missing_fields=missing_fields or [],
        extracted_data={
            "invoice_number": "INV-2026-001",
            "amount_text": f"IDR {amount}" if amount is not None else None,
            "currency": currency,
            "monetary_normalization": {"status": norm_status},
        },
    )


def test_load_and_validate_default_policy_succeeds():
    policy = load_and_validate_policy()
    assert policy.policy_id == "WF-POLICY-DEFAULT"
    assert policy.policy_version == "1.0.0"
    assert policy.rules.invoice.manager_approval.max_amount == Decimal("10000000")
    assert policy.rules.invoice.finance_approval.above_amount == Decimal("10000000")
    assert policy.security.self_approval_allowed is False
    assert policy.security.consequential_actions_require_approval is True


@pytest.mark.parametrize(
    ("amount", "expected_role", "expected_rule"),
    [
        (Decimal("5000000.00"), "manager", "invoice_manager_threshold"),
        (Decimal("9999999.99"), "manager", "invoice_manager_threshold"),
        (Decimal("10000000.00"), "manager", "invoice_manager_threshold"),
        (Decimal("10000000.01"), "finance_approver", "invoice_finance_threshold"),
        (Decimal("12500000.00"), "finance_approver", "invoice_finance_threshold"),
    ],
)
def test_invoice_threshold_boundaries(amount: Decimal, expected_role: str, expected_rule: str):
    res = _eval_invoice(amount)
    assert res.decision == PolicyDecisionStatus.ROUTED
    assert res.decision.value != "APPROVED"
    assert res.required_approver_role == expected_role
    assert res.rule_matched == expected_rule
    assert res.request_amount == amount
    assert res.currency == "IDR"
    assert res.requires_human_intervention is False
    assert res.decision_reason


def test_invoice_missing_ambiguous_foreign_and_zero_are_blocked():
    # Missing normalized amount.
    res_missing = _eval_invoice(None, norm_status="MISSING")
    assert res_missing.decision == PolicyDecisionStatus.BLOCKED
    assert res_missing.required_approver_role is None
    assert res_missing.requires_human_intervention is True

    # Ambiguous amount.
    res_amb = _eval_invoice(None, norm_status="AMBIGUOUS", status=WorkflowState.NEEDS_INFO.value, requires_review=True)
    assert res_amb.decision == PolicyDecisionStatus.BLOCKED

    # Foreign currency.
    res_usd = _eval_invoice(Decimal("500.00"), currency="USD")
    assert res_usd.decision == PolicyDecisionStatus.BLOCKED

    # Zero amount.
    res_zero = _eval_invoice(Decimal("0.00"))
    assert res_zero.decision == PolicyDecisionStatus.BLOCKED


def test_system_access_leave_equipment_and_unknown_policy_rules():
    # System access (including admin request -> still requires IT Admin approval!).
    sa_res = evaluate_policy(
        request_id="REQ-SA",
        category="system_access",
        request_status=WorkflowState.VALIDATING.value,
        extraction_amount=None,
        extraction_currency=None,
        extraction_requires_review=False,
        missing_fields=[],
        extracted_data={"system_name": "Production Database", "requested_access_level": "administrator"},
    )
    assert sa_res.decision == PolicyDecisionStatus.ROUTED
    assert sa_res.required_approver_role == "it_admin"
    assert sa_res.rule_matched == "system_access_it_admin"
    assert sa_res.decision_context["system_name"] == "Production Database"
    assert sa_res.decision_context["requested_access_level"] == "administrator"
    assert sa_res.decision_context["auto_privilege_granted"] is False

    # Leave.
    leave_res = evaluate_policy(
        request_id="REQ-LV",
        category="leave",
        request_status=WorkflowState.VALIDATING.value,
        extraction_amount=None,
        extraction_currency=None,
        extraction_requires_review=False,
        missing_fields=[],
        extracted_data={"leave_start_date": "2027-01-05", "leave_end_date": "2027-01-06", "leave_duration": 2},
    )
    assert leave_res.decision == PolicyDecisionStatus.ROUTED
    assert leave_res.required_approver_role == "manager"
    assert leave_res.rule_matched == "leave_manager_approval"

    # Invalid leave dates blocked.
    bad_leave = evaluate_policy(
        request_id="REQ-LV-BAD",
        category="leave",
        request_status=WorkflowState.NEEDS_INFO.value,
        extraction_amount=None,
        extraction_currency=None,
        extraction_requires_review=True,
        missing_fields=["valid_leave_date_range"],
        extracted_data={},
    )
    assert bad_leave.decision == PolicyDecisionStatus.BLOCKED

    # Equipment.
    eq_res = evaluate_policy(
        request_id="REQ-EQ",
        category="equipment",
        request_status=WorkflowState.VALIDATING.value,
        extraction_amount=None,
        extraction_currency=None,
        extraction_requires_review=False,
        missing_fields=[],
        extracted_data={
            "equipment_type": "laptop",
            "quantity": 1,
            "specifications": ["32 GB RAM"],
            "business_justification": "for my software development work",
        },
    )
    assert eq_res.decision == PolicyDecisionStatus.ROUTED
    assert eq_res.required_approver_role == "manager"
    assert eq_res.decision_context["equipment_type"] == "laptop"
    assert eq_res.decision_context["specifications"] == ["32 GB RAM"]

    # Incomplete equipment blocked.
    bad_eq = evaluate_policy(
        request_id="REQ-EQ-BAD",
        category="equipment",
        request_status=WorkflowState.VALIDATING.value,
        extraction_amount=None,
        extraction_currency=None,
        extraction_requires_review=False,
        missing_fields=[],
        extracted_data={},
    )
    assert bad_eq.decision == PolicyDecisionStatus.BLOCKED

    # Unknown category returns NO_MATCH.
    unk_res = evaluate_policy(
        request_id="REQ-UNK",
        category="unknown",
        request_status=WorkflowState.NEEDS_INFO.value,
        extraction_amount=None,
        extraction_currency=None,
        extraction_requires_review=True,
        missing_fields=["category"],
        extracted_data={},
    )
    assert unk_res.decision == PolicyDecisionStatus.NO_MATCH
    assert unk_res.required_approver_role is None
    assert unk_res.requires_human_intervention is True


def test_malformed_and_unsafe_policy_configurations_fail_closed(tmp_path: Path):
    base_yaml = Path("data/approval_policy.yaml").read_text(encoding="utf-8")

    # Threshold gap (manager max != finance above).
    gap_file = tmp_path / "gap_policy.yaml"
    gap_file.write_text(base_yaml.replace("above_amount: 10000000", "above_amount: 12000000"), encoding="utf-8")
    with pytest.raises(PolicyConfigurationError, match="gap or overlap"):
        load_and_validate_policy(gap_file)

    # Self-approval enabled -> rejected.
    self_file = tmp_path / "self_policy.yaml"
    self_file.write_text(base_yaml.replace("self_approval_allowed: false", "self_approval_allowed: true"), encoding="utf-8")
    with pytest.raises(PolicyConfigurationError, match="self_approval_allowed"):
        load_and_validate_policy(self_file)

    # Duplicate rule_id -> rejected.
    dup_file = tmp_path / "dup_policy.yaml"
    dup_file.write_text(
        base_yaml.replace('rule_id: "leave_manager_approval"', 'rule_id: "equipment_manager_approval"'),
        encoding="utf-8",
    )
    with pytest.raises(PolicyConfigurationError, match="unique"):
        load_and_validate_policy(dup_file)

    # Unknown approver role -> rejected.
    role_file = tmp_path / "role_policy.yaml"
    role_file.write_text(base_yaml.replace('approver_role: "it_admin"', 'approver_role: "ceo"'), encoding="utf-8")
    with pytest.raises(PolicyConfigurationError, match="approver_role"):
        load_and_validate_policy(role_file)

    # Missing file -> rejected.
    with pytest.raises(PolicyConfigurationError, match="not found"):
        load_and_validate_policy(tmp_path / "nonexistent.yaml")
