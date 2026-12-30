"""Frontend configuration for the DataSentinel Streamlit dashboard."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_API_URL = "http://127.0.0.1:8004"
DEFAULT_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class DashboardConfig:
    """Runtime settings for the dashboard (kept separate from backend settings)."""

    api_base_url: str
    request_timeout_seconds: float
    app_title: str = "DataSentinel"
    app_subtitle: str = "Data Governance & Privacy Intelligence"


def get_dashboard_config() -> DashboardConfig:
    """Read dashboard configuration from environment with safe local defaults."""
    raw_url = os.getenv("DATASENTINEL_API_URL", "").strip()
    base_url = (raw_url or DEFAULT_API_URL).rstrip("/")

    raw_timeout = os.getenv("DATASENTINEL_API_TIMEOUT", "").strip()
    try:
        timeout = float(raw_timeout) if raw_timeout else DEFAULT_TIMEOUT_SECONDS
        if timeout <= 0:
            timeout = DEFAULT_TIMEOUT_SECONDS
    except ValueError:
        timeout = DEFAULT_TIMEOUT_SECONDS

    return DashboardConfig(
        api_base_url=base_url,
        request_timeout_seconds=timeout,
    )
