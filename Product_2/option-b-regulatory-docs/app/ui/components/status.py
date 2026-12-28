"""Semantic, HTML-escaped editorial status indicators for Chancery & Ink."""

from __future__ import annotations

import html

_CLASS_MAP: dict[str, str] = {
    # Access classifications
    "public": "ri-badge-public",
    "internal": "ri-badge-internal",
    "restricted": "ri-badge-restricted",
    # Obligation classifications
    "requirement": "ri-badge-req",
    "prohibition": "ri-badge-pro",
    "permission": "ri-badge-excluded",
    "guidance": "ri-badge-excluded",
    "uncertain": "ri-badge-clarify",
    # Review statuses
    "approved": "ri-badge-approved",
    "rejected": "ri-badge-rejected",
    "pending": "ri-badge-pending",
    "needs_clarification": "ri-badge-clarify",
    # Confidence & answer statuses
    "high": "ri-badge-high",
    "medium": "ri-badge-medium",
    "low": "ri-badge-low",
    "answered": "ri-badge-cobalt",
    "insufficient_evidence": "ri-badge-clarify",
    # Deadline kinds
    "response_deadline": "ri-badge-cobalt",
    "minimum_retention": "ri-badge-req",
    "periodic_interval": "ri-badge-neutral",
    "absolute_date": "ri-badge-internal",
    "ambiguous": "ri-badge-clarify",
    # Audit statuses
    "success": "ri-badge-approved",
    "denied": "ri-badge-rejected",
    "failure": "ri-badge-clarify",
}

_LABEL_MAP: dict[str, str] = {
    "needs_clarification": "Needs Clarification",
    "insufficient_evidence": "Insufficient Evidence",
    "compliance_officer": "Compliance Officer",
    "internal_policy": "Internal Policy",
    "response_deadline": "Response Deadline",
    "minimum_retention": "Minimum Retention",
    "periodic_interval": "Periodic Interval",
    "absolute_date": "Absolute Date",
    "ambiguous": "Ambiguous",
}


def format_label(value: str | None) -> str:
    if not value:
        return "—"
    key = value.strip().lower()
    if key in _LABEL_MAP:
        return _LABEL_MAP[key]
    return key.replace("_", " ").title()


def badge_html(value: str | None, *, label: str | None = None) -> str:
    raw = (value or "").strip().lower()
    css = _CLASS_MAP.get(raw, "ri-badge-neutral")
    display = html.escape(label if label is not None else format_label(value))
    return f'<span class="ri-badge {css}">{display}</span>'
