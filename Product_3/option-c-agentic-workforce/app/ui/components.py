"""Reusable Tactile Switchboard components and Altair charts for WorkFlowGuard."""

from __future__ import annotations

import html
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from app.ui.api_client import ApiClientError
from app.ui.formatting import (
    CATEGORY_ADAPTER_META,
    format_category,
    format_rate,
    format_status_label,
    format_timestamp,
    get_status_accent,
    get_status_colors,
)

PIPELINE_STATES: tuple[str, ...] = (
    "SUBMITTED",
    "VALIDATING",
    "NEEDS_INFO",
    "PENDING_APPROVAL",
    "REJECTED",
    "APPROVED",
    "EXECUTING",
    "COMPLETED",
    "FAILED",
)


def render_page_header(
    title: str,
    subtitle: str,
    *,
    eyebrow: str | None = None,
    meta: str | None = None,
) -> None:
    eyebrow_html = f'<div class="wfg-eyebrow">{html.escape(eyebrow)}</div>' if eyebrow else ""
    meta_html = f'<div class="wfg-freshness">{html.escape(meta)}</div>' if meta else ""
    st.markdown(
        f'<div class="wfg-header-wrap">'
        f"<div>{eyebrow_html}"
        f'<div class="wfg-page-title">{html.escape(title)}</div>'
        f'<div class="wfg-page-subtitle">{html.escape(subtitle)}</div></div>'
        f"{meta_html}</div>",
        unsafe_allow_html=True,
    )


def render_section_label(label: str, *, tag: str | None = None) -> None:
    tag_html = f'<span class="wfg-section-tag">{html.escape(tag)}</span>' if tag else ""
    st.markdown(
        f'<div class="wfg-section-label"><span>{html.escape(label)}</span>{tag_html}</div>',
        unsafe_allow_html=True,
    )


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
        '<div class="wfg-dev-strip">'
        "<span>DEV IDENTITY</span><span>·</span>"
        "<span>Simulated via <code>X-Employee-Id</code> (not production auth)</span>"
        "</div>",
        unsafe_allow_html=True,
    )


def render_simulation_disclaimer(custom_text: str | None = None) -> None:
    body = custom_text or (
        "All ERP, IAM, HR, and procurement operations run against local "
        "deterministic mock adapters. No real payments, accounts, leave entries, "
        "or purchase orders are created."
    )
    st.markdown(
        f'<div class="wfg-sim-bar"><strong>SIMULATION</strong>{html.escape(body)}</div>',
        unsafe_allow_html=True,
    )


def render_api_error(err: ApiClientError, *, context: str = "Operation") -> None:
    if err.is_connection_error:
        title, color = "BACKEND OFFLINE", "#DC2626"
    elif err.status_code == 401:
        title, color = "IDENTITY REJECTED · HTTP 401", "#DC2626"
    elif err.status_code == 403:
        title, color = "ACCESS DENIED · HTTP 403", "#DC2626"
    elif err.status_code == 404:
        title, color = "RECORD NOT FOUND · HTTP 404", "#6B6A65"
    elif err.status_code == 409:
        title, color = "INTERLOCK CONFLICT · HTTP 409", "#D97706"
    elif err.status_code == 422:
        title, color = "VALIDATION REJECTED · HTTP 422", "#DC2626"
    else:
        code_txt = f" · HTTP {err.status_code}" if err.status_code else ""
        title, color = f"ERROR{code_txt}", "#DC2626"

    st.markdown(
        f'<div class="wfg-receipt-err" style="--wfg-err-color:{color};">'
        f'<div class="wfg-receipt-head">{html.escape(title)} — {html.escape(context)}</div>'
        f'<div class="wfg-receipt-body">{html.escape(err.message)}</div>'
        f'<div class="wfg-receipt-meta">ERROR_CODE: {html.escape(err.error_code)}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def render_empty_state(title: str, description: str) -> None:
    st.markdown(
        f'<div class="wfg-detail-card" style="text-align:center;color:#6B6A65;border-style:dashed;">'
        f'<div style="font-family:var(--wfg-font-mono);font-size:0.74rem;font-weight:600;'
        f'text-transform:uppercase;letter-spacing:0.06em;color:#18181B;margin-bottom:0.2rem;">'
        f"{html.escape(title)}</div>"
        f'<div style="font-size:0.80rem;">{html.escape(description)}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def render_pipeline_telemetry_strip(current_counts: dict[str, int]) -> None:
    """Horizontal mechanical node strip over real persisted current-state counts."""
    total = sum(int(current_counts.get(s, 0)) for s in PIPELINE_STATES)
    nodes = []
    for state in PIPELINE_STATES:
        cnt = int(current_counts.get(state, 0))
        color = get_status_accent(state)
        pct = (cnt / total * 100.0) if total > 0 else 0.0
        label = state.replace("_", " ")
        nodes.append(
            f'<div class="wfg-pipe-node" style="--wfg-node-color:{color};">'
            f'<div class="wfg-pipe-code" title="{html.escape(state)}">{html.escape(label)}</div>'
            f'<div class="wfg-pipe-count">{cnt}</div>'
            f'<div class="wfg-pipe-bar"><span style="width:{pct:.1f}%;"></span></div>'
            f"</div>"
        )
    st.markdown(f'<div class="wfg-pipeline">{"".join(nodes)}</div>', unsafe_allow_html=True)


def render_category_load_matrix(categories: list[dict[str, Any]]) -> None:
    """Four-channel operational load matrix backed by real category analytics."""
    by_key = {str(c.get("category")): c for c in categories}
    max_total = max(
        (int((by_key.get(k) or {}).get("total_requests", 0)) for k in CATEGORY_ADAPTER_META),
        default=0,
    )
    bays = []
    for key, (title, adapter_lbl) in CATEGORY_ADAPTER_META.items():
        data = by_key.get(key) or {}
        vol = int(data.get("total_requests", 0))
        dist = data.get("status_distribution") or {}
        pend = int(dist.get("PENDING_APPROVAL", 0))
        done = int(data.get("completed_executions", 0))
        rate_str = format_rate(data.get("execution_success_rate"))
        width_pct = (vol / max_total * 100.0) if max_total > 0 else 0.0
        bays.append(
            f'<div class="wfg-cat-bay">'
            f'<div class="wfg-cat-top">'
            f'<span class="wfg-cat-name">{html.escape(title)}</span>'
            f'<span class="wfg-cat-adapter">{html.escape(adapter_lbl)}</span>'
            f"</div>"
            f'<div class="wfg-cat-vol">{vol} <span style="font-size:0.68rem;color:#6B6A65;font-weight:400;">REQ</span></div>'
            f'<div class="wfg-load-track"><div class="wfg-load-fill" style="width:{width_pct:.1f}%;"></div></div>'
            f'<div class="wfg-cat-foot">'
            f"<span>PENDING: {pend}</span><span>DONE: {done}</span><span>RATE: {html.escape(rate_str)}</span>"
            f"</div></div>"
        )
    st.markdown(f'<div class="wfg-cat-grid">{"".join(bays)}</div>', unsafe_allow_html=True)


def render_kv_rows(rows: list[tuple[str, str]]) -> str:
    trs = "".join(
        f'<tr><td class="wfg-kv-k">{html.escape(str(k))}</td>'
        f'<td class="wfg-kv-v">{html.escape(str(v))}</td></tr>'
        for k, v in rows
    )
    return f'<table class="wfg-kv-table">{trs}</table>'


def render_vertical_timeline(entries: list[dict[str, Any]]) -> None:
    """Vertical technical event ledger with hairline rail and state markers."""
    if not entries:
        render_empty_state("Empty Timeline", "No persisted events are recorded for this identifier.")
        return

    items_html = []
    for entry in entries:
        etype = str(entry.get("entry_type") or "audit_event")
        outcome = str(entry.get("outcome") or "info")
        action = str(entry.get("action") or "EVENT")
        if outcome == "failure":
            dot_color = "#DC2626"
        elif outcome == "success":
            dot_color = "#059669"
        elif etype == "execution_attempt":
            dot_color = "#0D9488"
        elif "NEEDS_INFO" in action or "PENDING" in action:
            dot_color = "#D97706"
        else:
            dot_color = "#18181B"

        attempt_cls = " wfg-tl-item-attempt" if etype == "execution_attempt" else ""
        type_tag = "ATTEMPT" if etype == "execution_attempt" else "AUDIT"
        actor = entry.get("actor_id") or "—"
        ev_id = entry.get("event_id") or "—"
        prev_st = entry.get("previous_status")
        new_st = entry.get("new_status")
        trans = f"{prev_st or '—'} → {new_st}" if new_st else ""

        meta_parts = [f"TYPE: {type_tag}", f"ACTOR: {actor}"]
        if ev_id != "—":
            meta_parts.append(f"EVENT: {str(ev_id)[:18]}")
        if trans:
            meta_parts.append(f"STATE: {trans}")

        items_html.append(
            f'<div class="wfg-tl-item{attempt_cls}" style="--wfg-tl-color:{dot_color};">'
            f'<span class="wfg-tl-dot"></span>'
            f'<div class="wfg-tl-head">'
            f'<span class="wfg-tl-action">{html.escape(action)}</span>'
            f'<span class="wfg-tl-ts">{html.escape(format_timestamp(entry.get("timestamp")))}</span>'
            f"</div>"
            f'<div class="wfg-tl-summary">{html.escape(str(entry.get("summary") or ""))}</div>'
            f'<div class="wfg-tl-meta">{html.escape("  ·  ".join(meta_parts))}</div>'
            f"</div>"
        )
    st.markdown(f'<div class="wfg-tl">{"".join(items_html)}</div>', unsafe_allow_html=True)


def _style_chart(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure(background="transparent", font="IBM Plex Mono, monospace")
        .configure_view(stroke=None)
        .configure_axis(
            labelColor="#6B6A65",
            titleColor="#6B6A65",
            gridColor="#E2E1D9",
            domainColor="#D4D3CC",
            tickColor="#D4D3CC",
            labelFontSize=10,
            titleFontSize=10,
        )
        .configure_legend(
            labelColor="#18181B",
            labelFontSize=10,
            symbolType="square",
            symbolSize=64,
        )
    )


def build_funnel_chart(current_counts: dict[str, int], historical_counts: dict[str, int]) -> alt.Chart | None:
    rows = []
    for idx, stage in enumerate(PIPELINE_STATES):
        label = format_status_label(stage)
        rows.append({"Stage": label, "Order": idx, "Count": int(current_counts.get(stage, 0)), "Series": "Current State"})
        rows.append({"Stage": label, "Order": idx, "Count": int(historical_counts.get(stage, 0)), "Series": "Historical (Distinct)"})
    if not rows or all(r["Count"] == 0 for r in rows):
        return None
    df = pd.DataFrame(rows)
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopRight=1, cornerRadiusBottomRight=1)
        .encode(
            x=alt.X("Count:Q", title="Request Count", axis=alt.Axis(tickMinStep=1)),
            y=alt.Y("Stage:N", sort=alt.SortField("Order"), title=None),
            yOffset="Series:N",
            color=alt.Color(
                "Series:N",
                scale=alt.Scale(
                    domain=["Current State", "Historical (Distinct)"],
                    range=["#18181B", "#A8A79F"],
                ),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=["Stage:N", "Series:N", "Count:Q"],
        )
        .properties(height=285)
    )
    return _style_chart(chart)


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
    chart = (
        alt.Chart(df)
        .mark_bar(color="#4F46E5", cornerRadiusTopLeft=1, cornerRadiusTopRight=1)
        .encode(
            x=alt.X("Category:N", sort="-y", title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("Requests:Q", title="Requests", axis=alt.Axis(tickMinStep=1)),
            tooltip=["Category:N", "Requests:Q"],
        )
        .properties(height=245)
    )
    return _style_chart(chart)


def build_integration_outcomes_chart(integrations: list[dict[str, Any]]) -> alt.Chart | None:
    rows = []
    for item in integrations:
        name = str(item.get("integration_name", "unknown"))
        rows.append({"Adapter": name, "Outcome": "Succeeded", "Attempts": int(item.get("successful_attempts", 0))})
        rows.append({"Adapter": name, "Outcome": "Failed", "Attempts": int(item.get("failed_attempts", 0))})
    if not rows or all(r["Attempts"] == 0 for r in rows):
        return None
    df = pd.DataFrame(rows)
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopLeft=1, cornerRadiusTopRight=1)
        .encode(
            x=alt.X("Adapter:N", title=None, axis=alt.Axis(labelAngle=-12)),
            y=alt.Y("Attempts:Q", title="Simulated Attempts", axis=alt.Axis(tickMinStep=1)),
            color=alt.Color(
                "Outcome:N",
                scale=alt.Scale(domain=["Succeeded", "Failed"], range=["#059669", "#DC2626"]),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=["Adapter:N", "Outcome:N", "Attempts:Q"],
        )
        .properties(height=240)
    )
    return _style_chart(chart)


def build_failure_breakdown_chart(failure_data: dict[str, Any]) -> alt.Chart | None:
    rows = [
        {"Metric": "Failed Attempts", "Count": int(failure_data.get("failed_attempts", 0)), "Color": "#DC2626"},
        {"Metric": "Logical Failures", "Count": int(failure_data.get("failed_logical_executions", 0)), "Color": "#991B1B"},
        {"Metric": "Recovered", "Count": int(failure_data.get("recovered_executions", 0)), "Color": "#059669"},
        {"Metric": "Unresolved", "Count": int(failure_data.get("unresolved_failed_executions", 0)), "Color": "#D97706"},
        {"Metric": "Exhausted Retries", "Count": int(failure_data.get("exhausted_retry_count", 0)), "Color": "#18181B"},
    ]
    if all(r["Count"] == 0 for r in rows):
        return None
    df = pd.DataFrame(rows)
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopRight=1, cornerRadiusBottomRight=1)
        .encode(
            x=alt.X("Count:Q", title="Count", axis=alt.Axis(tickMinStep=1)),
            y=alt.Y("Metric:N", sort=[r["Metric"] for r in rows], title=None),
            color=alt.Color("Color:N", scale=None, legend=None),
            tooltip=["Metric:N", "Count:Q"],
        )
        .properties(height=220)
    )
    return _style_chart(chart)
