"""Configuration and synthetic development employee catalog for the Streamlit UI."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from scripts.seed_employees import SYNTHETIC_EMPLOYEES

DEFAULT_API_BASE_URL = "http://127.0.0.1:8003"
DEFAULT_API_TIMEOUT_SECONDS = 15.0
DEFAULT_IDENTITY_HEADER = "X-Employee-Id"


@dataclass(frozen=True)
class DashboardSettings:
    """Environment-driven settings for the WorkFlowGuard Streamlit dashboard."""

    api_base_url: str = DEFAULT_API_BASE_URL
    api_prefix: str = "/api"
    timeout_seconds: float = DEFAULT_API_TIMEOUT_SECONDS
    identity_header: str = DEFAULT_IDENTITY_HEADER
    app_name: str = "WorkFlowGuard"


def load_dashboard_settings() -> DashboardSettings:
    """Read dashboard settings from environment variables with safe local defaults."""
    base_url = (
        os.getenv("WORKFLOWGUARD_API_BASE_URL")
        or os.getenv("API_BASE_URL")
        or DEFAULT_API_BASE_URL
    ).strip().rstrip("/")
    api_prefix = os.getenv("API_PREFIX", "/api").strip()
    if not api_prefix.startswith("/"):
        api_prefix = "/" + api_prefix
    api_prefix = api_prefix.rstrip("/") or "/api"

    raw_timeout = os.getenv("WORKFLOWGUARD_API_TIMEOUT_SECONDS", str(DEFAULT_API_TIMEOUT_SECONDS))
    try:
        timeout = float(raw_timeout)
        if timeout <= 0:
            timeout = DEFAULT_API_TIMEOUT_SECONDS
    except ValueError:
        timeout = DEFAULT_API_TIMEOUT_SECONDS

    identity_header = os.getenv("DEV_IDENTITY_HEADER", DEFAULT_IDENTITY_HEADER).strip() or DEFAULT_IDENTITY_HEADER
    return DashboardSettings(
        api_base_url=base_url,
        api_prefix=api_prefix,
        timeout_seconds=timeout,
        identity_header=identity_header,
    )


def get_seeded_dev_employees() -> list[dict[str, Any]]:
    """Return the documented fictional development identities from ``seed_employees.py``.

    There is no backend ``/api/employees`` list endpoint in Stages 1–8, so the UI
    uses only the documented synthetic seed records for the dev identity selector.
    """
    return [
        {
            "employee_id": emp["employee_id"],
            "full_name": emp["full_name"],
            "role": emp["role"],
            "department": emp["department"],
            "email": emp["email"],
            "is_active": emp.get("is_active", True),
        }
        for emp in SYNTHETIC_EMPLOYEES
    ]


def get_employee_label(emp: dict[str, Any]) -> str:
    role_label = str(emp.get("role", "unknown")).replace("_", " ").title()
    return f"{emp['employee_id']} · {emp['full_name']} ({role_label})"


PRIVILEGED_ROLES = frozenset({"manager", "finance_approver", "it_admin"})
