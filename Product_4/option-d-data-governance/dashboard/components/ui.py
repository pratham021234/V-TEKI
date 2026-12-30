"""Reusable Cleanroom & Redaction Glass UI components for DataSentinel."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from dashboard.utils.formatting import format_timestamp

_BADGE_TONES: dict[str, str] = {
    # Sensitivity
    "RESTRICTED": "crimson",
    "CONFIDENTIAL": "rust",
    "REVIEW_REQUIRED": "amber",
    "INTERNAL": "slate",
    "PUBLIC": "teal",
    # Severity
    "CRITICAL": "crimson",
    "HIGH": "crimson",
    "MEDIUM": "amber",
    "LOW": "slate",
    # Statuses & decisions
    "OPEN": "slate",
    "PENDING": "slate",
    "PENDING_REVIEW": "amber",
    "IN_PROGRESS": "amber",
    "NEEDS_MORE_INFORMATION": "amber",
    "OWNER MISSING": "amber",
    "DESCRIPTION MISSING": "amber",
    "PURPOSE MISSING": "amber",
    "MISSING": "amber",
    "CONFIRMED": "teal",
    "COMPLETED": "teal",
    "RESOLVED": "teal",
    "ENABLED": "teal",
    "OK": "teal",
    "FALSE_POSITIVE": "slate",
    "CANCELLED": "slate",
    "DISABLED": "slate",
    "FAILED": "crimson",
    "DEGRADED": "amber",
    # Confidence bands
    "VERY_STRONG": "teal",
    "STRONG": "teal",
    "MODERATE": "amber",
    "WEAK": "crimson",
}


def badge_html(label: str | None) -> str:
    """Render an escaped semantic status/severity/sensitivity badge."""
    raw = (label or "UNKNOWN").strip()
    tone = _BADGE_TONES.get(raw.upper(), "slate")
    safe_label = html.escape(raw.replace("_", " "))
    return f'<span class="ds-badge ds-badge-{tone}">{safe_label}</span>'


def evidence_pill_html(label: str, *, tooltip: str = "Raw source values are omitted.", teal: bool = False) -> str:
    """Render a frosted-glass evidence pill with escaped label and tooltip."""
    cls = "ds-evidence-pill ds-evidence-pill-teal" if teal else "ds-evidence-pill"
    return (
        f'<span class="{cls}" title="{html.escape(tooltip)}">'
        f"{html.escape(label)}"
        "</span>"
    )


def render_telemetry_rail(
    *,
    connected: bool,
    api_url: str,
    metadata_populated: int | None = None,
    metadata_total: int | None = None,
) -> None:
    """Render the top privacy-safe telemetry rail (architectural statement + live status)."""
    dot_cls = "ds-brand-dot" if connected else "ds-brand-dot ds-brand-dot-err"
    conn_cls = "ds-rail-chip ds-rail-chip-ok" if connected else "ds-rail-chip ds-rail-chip-err"
    conn_label = "API CONNECTED" if connected else "API OFFLINE"

    meta_chip = ""
    if metadata_populated is not None and metadata_total:
        meta_pct = round((metadata_populated / metadata_total) * 100)
        chip_cls = "ds-rail-chip ds-rail-chip-ok" if meta_pct == 100 else "ds-rail-chip ds-rail-chip-warn"
        meta_chip = (
            f'<span class="{chip_cls}" title="Populated owner, description, and business purpose fields">'
            f"METADATA {metadata_populated}/{metadata_total} ({meta_pct}%)"
            "</span>"
        )

    st.markdown(
        f"""
        <div class="ds-telemetry-rail">
            <div class="ds-telemetry-left">
                <span class="ds-brand-inline">
                    <span class="{dot_cls}"></span>
                    DataSentinel
                </span>
                <span class="ds-telemetry-msg" title="Architectural privacy design: raw CSV values are processed in memory and not stored in governance tables.">
                    &#9679; IN-MEMORY PROFILING ONLY &middot; 0 RAW SAMPLES PERSISTED
                </span>
            </div>
            <div class="ds-telemetry-right">
                {meta_chip}
                <span class="{conn_cls}" title="{html.escape(api_url)}">{conn_label}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(kicker: str, title: str, subtitle: str) -> None:
    """Render a restrained Cleanroom laboratory page header."""
    st.markdown(
        f"""
        <div class="ds-page-header">
            <div class="ds-page-kicker">{html.escape(kicker)}</div>
            <h1 class="ds-page-title">{html.escape(title)}</h1>
            <p class="ds-page-sub">{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_section_title(title: str) -> None:
    """Render a monospaced hairline section divider."""
    st.markdown(
        f'<div class="ds-section-title">{html.escape(title)}</div>',
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: str | int,
    *,
    note: str = "",
    accent: str = "slate",
) -> None:
    """Render a clean bordered metric cell using tabular numerals."""
    accent_cls = (
        f"ds-kpi-accent-{accent}"
        if accent in {"teal", "amber", "red", "slate"}
        else "ds-kpi-accent-slate"
    )
    note_html = f'<div class="ds-kpi-note">{html.escape(note)}</div>' if note else ""
    st.markdown(
        f"""
        <div class="ds-kpi {accent_cls}">
            <div class="ds-kpi-label">{html.escape(label)}</div>
            <div class="ds-kpi-value ds-tabular">{html.escape(str(value))}</div>
            {note_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_callout(text: str, *, warning: bool = False) -> None:
    """Render an informational or dashed-amber warning callout banner."""
    cls = "ds-callout ds-callout-warn" if warning else "ds-callout"
    st.markdown(f'<div class="{cls}">{html.escape(text)}</div>', unsafe_allow_html=True)


def render_empty_state(title: str, detail: str) -> None:
    """Display a neutral empty-state notice."""
    st.info(f"**{title}** — {detail}")


def render_api_error(message: str) -> None:
    """Display a safe, actionable error banner without stack traces."""
    st.error(f"**Unable to complete request:** {message}")


def render_review_history_list(reviews: list[dict[str, Any]]) -> None:
    """Render chronological immutable review decisions for a finding."""
    if not reviews:
        st.caption("No human review decisions have been recorded for this finding yet.")
        return
    for rev in reviews:
        comment = html.escape(rev.get("comment") or "No comment provided.")
        reviewer = html.escape(str(rev.get("reviewer", "unknown")))
        ts = html.escape(format_timestamp(rev.get("created_at")))
        prev_st = html.escape(str(rev.get("previous_status", "—")))
        new_st = html.escape(str(rev.get("new_status", "—")))
        st.markdown(
            f"""
            <div class="ds-card">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;">
                    <span>{badge_html(rev.get("decision"))} &nbsp;<strong>{reviewer}</strong></span>
                    <span class="ds-mono" style="font-size:0.72rem;color:#54686B;">{ts}</span>
                </div>
                <div style="font-size:0.76rem;color:#54686B;margin-top:0.35rem;">
                    Transition: <code>{prev_st}</code> &rarr; <code>{new_st}</code>
                </div>
                <div style="font-size:0.84rem;color:#0B1F23;margin-top:0.32rem;">{comment}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_footer_disclaimer() -> None:
    """Consistent non-compliance-certification footer across all lenses."""
    st.markdown(
        '<div class="ds-footer">'
        "DataSentinel &mdash; Cleanroom &amp; Redaction Glass UI. Deterministic assessment prototype "
        "operating on synthetic data. Policy findings and ratios do not certify legal or regulatory "
        "compliance, and reviewer identifiers are self-declared (no authentication implemented)."
        "</div>",
        unsafe_allow_html=True,
    )
