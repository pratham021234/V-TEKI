"""Pydantic validation schemas for YAML privacy policy configuration."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

_ALLOWED_SEVERITIES = frozenset({"low", "medium", "high", "critical"})


class PolicyRuleConfig(BaseModel):
    """Single governance policy entry loaded from ``data/policies.yaml``."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    description: str
    condition: dict[str, Any]
    severity: str
    recommendation: str
    enabled: bool = True

    @field_validator("id", "name", "description", "recommendation")
    @classmethod
    def _validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Policy text field cannot be empty.")
        return cleaned

    @field_validator("severity")
    @classmethod
    def _validate_severity(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in _ALLOWED_SEVERITIES:
            allowed = ", ".join(sorted(_ALLOWED_SEVERITIES))
            raise ValueError(f"Policy severity must be one of: {allowed}.")
        return cleaned

    @field_validator("condition")
    @classmethod
    def _validate_condition(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not value:
            raise ValueError("Policy condition cannot be empty.")
        return value


class PolicyFileConfig(BaseModel):
    """Top-level structure of ``data/policies.yaml``."""

    model_config = ConfigDict(extra="forbid")

    policy_version: str
    policies: list[PolicyRuleConfig]

    @field_validator("policies")
    @classmethod
    def _validate_unique_policy_ids(
        cls,
        policies: list[PolicyRuleConfig],
    ) -> list[PolicyRuleConfig]:
        if not policies:
            raise ValueError("At least one policy must be defined.")
        seen: set[str] = set()
        for policy in policies:
            if policy.id in seen:
                raise ValueError(f"Duplicate policy id found: {policy.id}")
            seen.add(policy.id)
        return policies
