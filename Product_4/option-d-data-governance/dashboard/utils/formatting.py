"""Formatting helpers for timestamps, ratios, and safe display values."""

from __future__ import annotations

from datetime import datetime, timezone


def format_timestamp(value: str | None) -> str:
    """Format an ISO-8601 timestamp into a concise UTC display string."""
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return value


def format_ratio_pct(value: float | None) -> str:
    """Render a 0.0–1.0 ratio as a clean percentage string."""
    if value is None:
        return "N/A"
    return f"{round(value * 100.0, 1):.1f}%"


def display_or_missing(value: str | None, fallback: str = "Missing") -> str:
    """Return non-empty string or explicit missing label (never invents metadata)."""
    if value is None or not str(value).strip():
        return fallback
    return str(value).strip()


def is_overdue(due_date_iso: str | None, status: str) -> bool:
    """Return True when an OPEN/IN_PROGRESS remediation has passed its due date."""
    if not due_date_iso or status not in {"OPEN", "IN_PROGRESS"}:
        return False
    try:
        dt = datetime.fromisoformat(due_date_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt < datetime.now(timezone.utc)
    except ValueError:
        return False
