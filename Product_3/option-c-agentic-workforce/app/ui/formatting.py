"""Formatting helpers for statuses, IDR amounts, UTC timestamps, and nullable rates."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

# Tactile Switchboard semantic palette (never color-only: every entry includes a label)
# status: (label, ink_hex, bg_hex, accent_border_hex)
STATUS_STYLES: dict[str, tuple[str, str, str, str]] = {
    "SUBMITTED": ("Submitted", "#18181B", "#E7E6DF", "#52525B"),
    "VALIDATING": ("Validating", "#3730A3", "#EEF2FF", "#4F46E5"),
    "NEEDS_INFO": ("Needs Info", "#92400E", "#FEF3C7", "#D97706"),
    "PENDING_APPROVAL": ("Pending Approval", "#92400E", "#FEF3C7", "#D97706"),
    "APPROVED": ("Approved", "#065F46", "#ECFDF5", "#059669"),
    "REJECTED": ("Rejected", "#991B1B", "#FEF2F2", "#DC2626"),
    "EXECUTING": ("Executing", "#115E59", "#F0FDFA", "#0D9488"),
    "COMPLETED": ("Completed", "#065F46", "#ECFDF5", "#059669"),
    "FAILED": ("Failed", "#991B1B", "#FEF2F2", "#DC2626"),
    "CANCELLED": ("Cancelled", "#52525B", "#E7E6DF", "#71717A"),
    "PENDING": ("Pending", "#92400E", "#FEF3C7", "#D97706"),
    "RUNNING": ("Running", "#115E59", "#F0FDFA", "#0D9488"),
    "SUCCEEDED": ("Succeeded", "#065F46", "#ECFDF5", "#059669"),
    "pending": ("Pending", "#92400E", "#FEF3C7", "#D97706"),
    "approved": ("Approved", "#065F46", "#ECFDF5", "#059669"),
    "rejected": ("Rejected", "#991B1B", "#FEF2F2", "#DC2626"),
    "success": ("Success", "#065F46", "#ECFDF5", "#059669"),
    "failure": ("Failure", "#991B1B", "#FEF2F2", "#DC2626"),
    "info": ("Info", "#3F3F46", "#E7E6DF", "#6B6A65"),
}

CATEGORY_LABELS: dict[str, str] = {
    "invoice": "Invoice Payment",
    "system_access": "System Access",
    "leave": "Leave Request",
    "equipment": "Equipment",
    "unknown": "Unknown",
    "unclassified": "Unclassified",
}

CATEGORY_ADAPTER_META: dict[str, tuple[str, str]] = {
    "invoice": ("Invoice Payment", "Mock ERP"),
    "system_access": ("System Access", "Mock IAM"),
    "leave": ("Leave Request", "Mock HR"),
    "equipment": ("Equipment", "Mock Procurement"),
}


def format_status_label(status: str | None) -> str:
    if not status:
        return "Unknown"
    if status in STATUS_STYLES:
        return STATUS_STYLES[status][0]
    return status.replace("_", " ").title()


def get_status_colors(status: str | None) -> tuple[str, str]:
    if status and status in STATUS_STYLES:
        return STATUS_STYLES[status][1], STATUS_STYLES[status][2]
    return "#3F3F46", "#E7E6DF"


def get_status_accent(status: str | None) -> str:
    if status and status in STATUS_STYLES:
        return STATUS_STYLES[status][3]
    return "#6B6A65"


def format_category(category: str | None) -> str:
    if not category:
        return "Unclassified"
    return CATEGORY_LABELS.get(category.lower(), category.replace("_", " ").title())


def format_role(role: str | None) -> str:
    if not role:
        return "—"
    return role.replace("_", " ").title()


def format_rate(rate: float | int | None) -> str:
    """Format a 0..1 ratio cleanly without ever masking ``None`` as ``0%``."""
    if rate is None:
        return "N/A"
    try:
        numeric = float(rate)
    except (TypeError, ValueError):
        return "N/A"
    return f"{numeric * 100:.1f}%"


def format_duration_ms(ms: float | int | None) -> str:
    if ms is None:
        return "N/A"
    try:
        val = float(ms)
    except (TypeError, ValueError):
        return "N/A"
    if val >= 1000:
        return f"{val / 1000:.2f} s"
    return f"{val:.2f} ms"


def format_seconds(sec: float | int | None) -> str:
    if sec is None:
        return "N/A"
    try:
        val = float(sec)
    except (TypeError, ValueError):
        return "N/A"
    if val < 60:
        return f"{val:.1f} s"
    if val < 3600:
        return f"{val / 60:.1f} min"
    return f"{val / 3600:.1f} h"


def format_idr(amount: Any, currency: str | None = "IDR") -> str:
    """Format normalized monetary values cleanly without binary float rounding."""
    if amount is None or str(amount).strip() == "":
        return "—"
    try:
        dec = Decimal(str(amount))
    except InvalidOperation:
        return str(amount)
    code = (currency or "IDR").upper()
    if dec == dec.to_integral_value():
        return f"{code} {int(dec):,}"
    return f"{code} {dec:,.2f}"


def format_timestamp(value: str | datetime | None) -> str:
    if not value:
        return "—"
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return str(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M UTC")
