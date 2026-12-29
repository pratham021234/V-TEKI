"""Reusable UI rendering components and Altair charts for WorkFlowGuard."""

from __future__ import annotations

import html
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from app.ui.api_client import ApiClientError
from app.ui.formatting import (
    format_category,
    format_status_label,
    get_status_colors,
)


def render_page_header(title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="wfg-page-title">{html.escape(title)}</div>'
        f'<div class="wfg-page-subtitle">{html.escape(subtitle)}</div>',
        unsafe_allow_html=True,
    )


def render_section_label(label: str) -> None:
    st.markdown(f'<div class="wfg-section-label">{html.escape(label)}</div>', unsafe_allow_html=True)


def render_status_badge(status: str | None) -> str:
    label = html.escape(format_status_label(status))
    fg, bg = get_status_colors(status)
    return f'<span class="wfg-badge" style="color:{fg};background:{bg};">{label}</span>'


def render_kpi_card(label: str, value: str, help_text: str = "") -> None:
    help_html = f'<div class="wfg-kpi-help">{html.escape(help_text)}</div>' if help_text else ""
    st.markdown(
        f'<div class="wfg-kpi-card">'
        f'<div class="wfg-kpi-label">{html.escape(label)}</div>'
        f'<div class="wfg-kpi-value">{html.escape(value)}</div>'
        f"{help_html}"
        f"</div>",
        unsafe_allow_html=True,
    )


def render_dev_identity_notice() -> None:
    st.markdown(
        '<div class="wfg-notice">'
        "<strong>Development Environment:</strong> Identity is simulated via the "
        "<code>X-Employee-Id</code> header using seeded fictional records. "
        "This is <strong>not</strong> production authentication."
        "</div>",
        unsafe_allow_html=True,
    )


def render_simulation_disclaimer(custom_text: str | None = None) -> None:
    body = custom_text or (
        "Simulated enterprise execution: all ERP, IAM, HR, and procurement "
        "actions run against local deterministic mock adapters. No real payments, "
        "accounts, leave entries, or purchase orders are created."
    )
    st.markdown(
        f'<div class="wfg-sim-bar"><strong>Simulation Notice:</strong> {html.escape(body)}</div>',
        unsafe_allow_html=True,
    )


def render_api_error(err: ApiClientError, *, context: str = "Operation") -> None:
    if err.is_connection_error:
        st.error(f"**Backend Unavailable ({context}):** {err.message}")
    elif err.status_code == 401:
        st.error(f"**Identity Rejected (HTTP 401 — {context}):** {err.message}")
    elif err.status_code == 403:
        st.warning(f"**Access Restricted (HTTP 403 — {context}):** {err.message}")
    elif err.status_code == 404:
        st.info(f"**Not Found (HTTP 404 — {context}):** {err.message}")
    elif err.status_code == 409:
        st.warning(f"**Workflow Conflict (HTTP 409 — {context}):** {err.message}")
    elif err.status_code == 422:
        st.error(f"**Validation Error (HTTP 422 — {context}):** {err.message}")
    else:
        code_txt = f"HTTP {err.status_code} — " if err.status_code else ""
        st.error(f"**{context} Failed ({code_txt}{err.error_code}):** {err.message}")


def render_empty_state(title: str, description: str) -> None:
    st.markdown(
        f'<div class="wfg-detail-card" style="text-align:center;color:#64748B;">'
        f'<div style="font-weight:600;color:#334155;margin-bottom:0.2rem;">{html.escape(title)}</div>'
        f'<div style="font-size:0.84rem;">{html.escape(description)}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def build_funnel_chart(current_counts: dict[str, int], historical_counts: dict[str, int]) -> alt.Chart | None:
    ordered_stages = [
        "SUBMITTED",
        "VALIDATING",
        "NEEDS_INFO",
        "PENDING_APPROVAL",
        "APPROVED",
        "REJECTED",
        "EXECUTING",
        "COMPLETED",
        "FAILED",
    ]
    rows = []
    for stage in ordered_stages:
        label = format_status_label(stage)
        rows.append({"Stage": label, "Order": ordered_stages.index(stage), "Count": int(current_counts.get(stage, 0)), "Series": "Current State"})
        rows.append({"Stage": label, "Order": ordered_stages.index(stage), "Count": int(historical_counts.get(stage, 0)), "Series": "Historical (Distinct Requests)"})
    if not rows or all(r["Count"] == 0 for r in rows):
        return None
    df = pd.DataFrame(rows)
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3)
        .encode(
            x=alt.X("Count:Q", title="Request Count", axis=alt.Axis(tickMinStep=1)),
            y=alt.Y("Stage:N", sort=alt.SortField("Order"), title=None),
            yOffset="Series:N",
            color=alt.Color(
                "Series:N",
                scale=alt.Scale(
                    domain=["Current State", "Historical (Distinct Requests)"],
                    range=["#1D4ED8", "#94A3B8"],
                ),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=["Stage:N", "Series:N", "Count:Q"],
        )
        .properties(height=300)
        .configure_view(stroke=None)
    )


def build_category_chart(categories: list[dict[str, Any]]) -> alt.Chart | None:
    rows = [
        {
            "Category": format_category(item.get("category")),
            "Requests": int(item.get("total_requests", 0)),
        }
        for item in categories
        if int(item.get("total_requests", 0)) > 0
    ]
    if not rows:
        return None
    df = pd.DataFrame(rows)
    return (
        alt.Chart(df)
        .mark_bar(color="#1D4ED8", cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X("Category:N", sort="-y", title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("Requests:Q", title="Total Requests", axis=alt.Axis(tickMinStep=1)),
            tooltip=["Category:N", "Requests:Q"],
        )
        .properties(height=260)
        .configure_view(stroke=None)
    )


def build_integration_outcomes_chart(integrations: list[dict[str, Any]]) -> alt.Chart | None:
    rows = []
    for item in integrations:
        name = str(item.get("integration_name", "unknown"))
        rows.append({"Adapter": name, "Outcome": "Succeeded", "Attempts": int(item.get("successful_attempts", 0))})
        rows.append({"Adapter": name, "Outcome": "Failed", "Attempts": int(item.get("failed_attempts", 0))})
    if not rows or all(r["Attempts"] == 0 for r in rows):
        return None
    df = pd.DataFrame(rows)
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
        .encode(
            x=alt.X("Adapter:N", title=None, axis=alt.Axis(labelAngle=-15)),
            y=alt.Y("Attempts:Q", title="Simulated Attempts", axis=alt.Axis(tickMinStep=1)),
            color=alt.Color(
                "Outcome:N",
                scale=alt.Scale(domain=["Succeeded", "Failed"], range=["#16A34A", "#DC2626"]),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=["Adapter:N", "Outcome:N", "Attempts:Q"],
        )
        .properties(height=250)
        .configure_view(stroke=None)
    )


def build_failure_breakdown_chart(failure_data: dict[str, Any]) -> alt.Chart | None:
    rows = [
        {"Category": "Failed Attempts", "Count": int(failure_data.get("failed_attempts", 0)), "Color": "#DC2626"},
        {"Category": "Logical Failures", "Count": int(failure_data.get("failed_logical_executions", 0)), "Color": "#B91C1C"},
        {"Category": "Recovered", "Count": int(failure_data.get("recovered_executions", 0)), "Color": "#16A34A"},
        {"Category": "Unresolved", "Count": int(failure_data.get("unresolved_failed_executions", 0)), "Color": "#D97706"},
        {"Category": "Exhausted Retries", "Count": int(failure_data.get("exhausted_retry_count", 0)), "Color": "#7F1D1D"},
    ]
    if all(r["Count"] == 0 for r in rows):
        return None
    df = pd.DataFrame(rows)
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3)
        .encode(
            x=alt.X("Count:Q", title="Count", axis=alt.Axis(tickMinStep=1)),
            y=alt.Y("Category:N", sort=[r["Category"] for r in rows], title=None),
            color=alt.Color("Color:N", scale=None, legend=None),
            tooltip=["Category:N", "Count:Q"],
        )
        .properties(height=230)
        .configure_view(stroke=None)
    )
