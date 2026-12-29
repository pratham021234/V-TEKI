"""Overview operational dashboard page (Stage 9)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiClientError, WorkFlowGuardAPIClient
from app.ui.components import (
    build_category_chart,
    build_failure_breakdown_chart,
    build_funnel_chart,
    build_integration_outcomes_chart,
    render_api_error,
    render_empty_state,
    render_kpi_card,
    render_page_header,
    render_section_label,
    render_simulation_disclaimer,
)
from app.ui.formatting import (
    format_category,
    format_duration_ms,
    format_rate,
    format_status_label,
    format_timestamp,
)
from app.ui.state import get_cached_for_employee, invalidate_scoped_cache

_PERIOD_OPTIONS = ("all", "24h", "7d", "30d", "90d")


def render(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    render_page_header(
        "Operational Overview",
        "Real-time workflow health, approvals, and simulated execution metrics from persisted backend records.",
    )

    col_period, col_spacer, col_refresh = st.columns([2, 6, 1.5])
    with col_period:
        period = st.selectbox(
            "Time window (UTC)",
            options=_PERIOD_OPTIONS,
            index=0,
            key="wfg_overview_period",
        )
    with col_refresh:
        st.markdown("<div style='height:1.65rem;'></div>", unsafe_allow_html=True)
        if st.button("Refresh", key="wfg_overview_refresh", width="stretch"):
            invalidate_scoped_cache(st.session_state)
            st.rerun()

    emp_id = employee["employee_id"]

    with st.spinner("Loading operational analytics from WorkFlowGuard API..."):
        try:
            overview = get_cached_for_employee(
                st.session_state,
                employee_id=emp_id,
                cache_key=f"overview:{period}",
                loader=lambda: client.get_overview_analytics(period=period),
            )
            funnel = get_cached_for_employee(
                st.session_state,
                employee_id=emp_id,
                cache_key=f"funnel:{period}",
                loader=lambda: client.get_workflow_funnel(period=period),
            )
            categories = get_cached_for_employee(
                st.session_state,
                employee_id=emp_id,
                cache_key=f"categories:{period}",
                loader=lambda: client.get_category_analytics(period=period),
            )
            integrations = get_cached_for_employee(
                st.session_state,
                employee_id=emp_id,
                cache_key=f"integrations:{period}",
                loader=lambda: client.get_integration_analytics(period=period),
            )
            failures = get_cached_for_employee(
                st.session_state,
                employee_id=emp_id,
                cache_key=f"failures:{period}",
                loader=lambda: client.get_failure_analytics(period=period),
            )
        except ApiClientError as err:
            render_api_error(err, context="Operational Overview")
            if err.status_code == 403:
                st.info(
                    "Aggregate operational analytics are restricted to **Manager**, "
                    "**Finance Approver**, and **IT Admin** roles. Switch to one of "
                    "those development identities in the sidebar to inspect overview "
                    "metrics, or use **Requests**, **New Request**, and **Audit Explorer** "
                    "for your own workflows."
                )
            return

    render_simulation_disclaimer(overview.get("simulated_metrics_note"))

    # KPI Row 1 — Core workflow counts
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Total Requests", str(overview.get("total_requests", 0)), f"In window: {overview.get('requests_in_window', 0)}")
    with c2:
        render_kpi_card("Pending Approvals", str(overview.get("pending_approval_count", 0)), "Awaiting human decision")
    with c3:
        render_kpi_card("Completed", str(overview.get("completed_execution_count", 0)), "Simulated executions succeeded")
    with c4:
        render_kpi_card("Needs Info", str(overview.get("needs_info_count", 0)), "Incomplete or ambiguous")
    with c5:
        render_kpi_card("Rejected", str(overview.get("rejected_count", 0)), "Denied by human approver")

    # KPI Row 2 — Reliability & rates (never displays 0% for null/undefined!)
    r1, r2, r3, r4, r5 = st.columns(5)
    with r1:
        render_kpi_card("Unresolved Failures", str(failures.get("unresolved_failed_executions", 0)), f"Failed attempts: {failures.get('failed_attempts', 0)}")
    with r2:
        render_kpi_card("Execution Success Rate", format_rate(overview.get("execution_success_rate")), "Completed / (Completed + Failed)")
    with r3:
        render_kpi_card("Approval Rate", format_rate(overview.get("approval_rate")), "Approved / (Approved + Rejected)")
    with r4:
        render_kpi_card("Retry Recovery Rate", format_rate(failures.get("retry_recovery_rate")), "Recovered / Logical failures")
    with r5:
        render_kpi_card("Avg Attempt Duration", format_duration_ms(overview.get("average_execution_duration_ms")), "Local mock adapter timing")

    # Charts row 1: Funnel + Category distribution
    left, right = st.columns([1.35, 1])
    with left:
        render_section_label("Workflow Funnel")
        funnel_chart = build_funnel_chart(
            funnel.get("current_state_counts") or {},
            funnel.get("historical_event_counts") or {},
        )
        if funnel_chart is not None:
            st.altair_chart(funnel_chart, width="stretch")
        else:
            render_empty_state("No Funnel Data", "No requests were recorded in the selected UTC window.")
        st.caption(
            "Current State partitions requests by their latest status. "
            "Historical counts count distinct requests that reached each audited stage (non-additive)."
        )

    with right:
        render_section_label("Request Category Distribution")
        cat_items = categories.get("categories") or []
        cat_chart = build_category_chart(cat_items)
        if cat_chart is not None:
            st.altair_chart(cat_chart, width="stretch")
        else:
            render_empty_state("No Category Data", "No categorized requests in the selected window.")
        st.caption("Categories are assigned deterministically by the backend rule engine.")

    # Charts row 2: Integration outcomes + Failure & recovery breakdown
    left2, right2 = st.columns([1.15, 1])
    with left2:
        render_section_label("Simulated Integration Outcomes")
        integ_items = integrations.get("integrations") or []
        integ_chart = build_integration_outcomes_chart(integ_items)
        if integ_chart is not None:
            st.altair_chart(integ_chart, width="stretch")
        else:
            render_empty_state("No Execution Attempts", "No simulated integration attempts recorded in this window.")
        if integ_items:
            df_int = pd.DataFrame(
                [
                    {
                        "Adapter": i.get("integration_name"),
                        "Category": format_category(i.get("category")),
                        "Attempts": i.get("total_attempts", 0),
                        "Succeeded": i.get("successful_attempts", 0),
                        "Failed": i.get("failed_attempts", 0),
                        "Failure Rate": format_rate(i.get("failure_rate")),
                        "Avg Duration": format_duration_ms(i.get("average_duration_ms")),
                        "Simulated": "Yes" if i.get("simulated", True) else "No",
                    }
                    for i in integ_items
                ]
            )
            st.dataframe(df_int, width="stretch", hide_index=True)

    with right2:
        render_section_label("Failure & Recovery Summary")
        fail_chart = build_failure_breakdown_chart(failures)
        if fail_chart is not None:
            st.altair_chart(fail_chart, width="stretch")
        else:
            render_empty_state("No Failures Recorded", "Zero failed execution attempts in the selected UTC window.")
        codes = failures.get("failure_codes") or {}
        if codes:
            st.dataframe(
                pd.DataFrame([{"Failure Code": k, "Count": v} for k, v in codes.items()]),
                width="stretch",
                hide_index=True,
            )

    # Recent operational activity (from audit search API)
    render_section_label("Recent Operational Activity")
    try:
        recent = get_cached_for_employee(
            st.session_state,
            employee_id=emp_id,
            cache_key=f"recent_audit:{period}",
            loader=lambda: client.search_audit_events(period=period, sort="desc", page=1, page_size=10),
        )
        items = recent.get("items") or []
        if not items:
            render_empty_state("No Recent Activity", "No audit events found for the selected time window.")
        else:
            df_recent = pd.DataFrame(
                [
                    {
                        "Timestamp (UTC)": format_timestamp(ev.get("timestamp")),
                        "Action": ev.get("action"),
                        "Outcome": format_status_label(ev.get("outcome")),
                        "Actor": ev.get("actor_id"),
                        "Request ID": ev.get("request_id") or "—",
                        "Category": format_category(ev.get("category")) if ev.get("category") else "—",
                        "Transition": f"{ev.get('previous_status') or '—'} → {ev.get('new_status') or '—'}",
                    }
                    for ev in items
                ]
            )
            st.dataframe(df_recent, width="stretch", hide_index=True)
    except ApiClientError as err:
        render_api_error(err, context="Recent Activity")
