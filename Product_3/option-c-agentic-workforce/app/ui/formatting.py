"""Formatting helpers for statuses, IDR amounts, UTC timestamps, and nullable rates."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

# Semantic status palette: green=success, amber=pending/review, red=rejected/failed, blue=active/info
STATUS_STYLES: dict[str, tuple[str, str, str]] = {
    # status: (label, text_hex, bg_hex)
    "SUBMITTED": ("Submitted", "#1E40AF", "#DBEAFE"),
    "VALIDATING": ("Validating", "#1E40AF", "#EFF6FF"),
    "NEEDS_INFO": ("Needs Info", "#92400E", "#FEF3C7"),
    "PENDING_APPROVAL": ("Pending Approval", "#92400E", "#FEF3C7"),
    "APPROVED": ("Approved", "#166534", "#DCFCE7"),
    "REJECTED": ("Rejected", "#991B1B", "#FEE2E2"),
    "EXECUTING": ("Executing", "#1E40AF", "#DBEAFE"),
    "COMPLETED": ("Completed", "#166534", "#DCFCE7"),
    "FAILED": ("Failed", "#991B1B", "#FEE2E2"),
    "CANCELLED": ("Cancelled", "#475569", "#F1F5F9"),
    "PENDING": ("Pending", "#92400E", "#FEF3C7"),
    "RUNNING": ("Running", "#1E40AF", "#DBEAFE"),
    "SUCCEEDED": ("Succeeded", "#166534", "#DCFCE7"),
    "pending": ("Pending", "#92400E", "#FEF3C7"),
    "approved": ("Approved", "#166534", "#DCFCE7"),
    "rejected": ("Rejected", "#991B1B", "#FEE2E2"),
    "success": ("Success", "#166534", "#DCFCE7"),
    "failure": ("Failure", "#991B1B", "#FEE2E2"),
    "info": ("Info", "#334155", "#F1F5F9"),
}

CATEGORY_LABELS: dict[str, str] = {
    "invoice": "Invoice Payment",
    "system_access": "System Access",
    "leave": "Leave",
    "equipment": "Equipment",
    "unknown": "Unknown",
    "unclassified": "Unclassified",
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
    return "#334155", "#F1F5F9"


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
