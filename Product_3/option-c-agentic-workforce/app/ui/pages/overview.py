"""VIEW 01 — Control Board (Operations Overview)."""

from __future__ import annotations

from datetime import datetime, timezone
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
    render_category_load_matrix,
    render_empty_state,
    render_kpi_card,
    render_page_header,
    render_pipeline_telemetry_strip,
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
    emp_id = employee["employee_id"]

    # Control bar for UTC time window & refresh
    c_hdr, c_per, c_ref = st.columns([6.0, 1.5, 1.2], vertical_alignment="bottom")
    with c_hdr:
        render_page_header(
            "Control Board",
            "Workflow state, approval pressure and execution health.",
            eyebrow="OPERATIONS / LIVE WORKFLOW TELEMETRY",
            meta=f"VIEW UTC: {datetime.now(timezone.utc).strftime('%H:%M UTC')}",
        )
    with c_per:
        period = st.selectbox(
            "Window (UTC)",
            options=_PERIOD_OPTIONS,
            index=0,
            key="wfg_overview_period",
        )
    with c_ref:
        if st.button("Refresh", key="wfg_overview_refresh", width="stretch"):
            invalidate_scoped_cache(st.session_state)
            st.rerun()

    with st.spinner("Reading telemetry from WorkFlowGuard API..."):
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
            render_api_error(err, context="Control Board")
            if err.status_code == 403:
                st.info(
                    "Aggregate telemetry is restricted to **Manager**, **Finance Approver**, "
                    "and **IT Admin** roles. Switch Operator Keycard in the top rail to inspect "
                    "Control Board metrics, or use **Requests**, **New Request**, and "
                    "**Audit Explorer** for your own workflows."
                )
            return

    render_simulation_disclaimer(overview.get("simulated_metrics_note"))

    # ── Pipeline Telemetry Strip (actual persisted current-state counts) ──
    render_section_label("Pipeline Telemetry Strip", tag=f"WINDOW: {period.upper()} · CURRENT STATE")
    render_pipeline_telemetry_strip(funnel.get("current_state_counts") or {})

    # ── Category Load Matrix (4 channels) ─────────────────────────────────
    render_section_label("Category Load Matrix", tag="4 MOCK CHANNELS")
    cat_items = categories.get("categories") or []
    render_category_load_matrix(cat_items)

    # ── Operational Ratios & Pressure ─────────────────────────────────────
    render_section_label("Execution & Approval Telemetry", tag="EXPLICIT DENOMINATORS")
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        render_kpi_card("Total Requests", str(overview.get("total_requests", 0)), f"In window: {overview.get('requests_in_window', 0)}")
    with k2:
        render_kpi_card("Pending Approvals", str(overview.get("pending_approval_count", 0)), "Awaiting human gate")
    with k3:
        render_kpi_card("Unresolved Failures", str(failures.get("unresolved_failed_executions", 0)), f"Failed attempts: {failures.get('failed_attempts', 0)}")
    with k4:
        render_kpi_card("Execution Success", format_rate(overview.get("execution_success_rate")), "Completed / Terminal")
    with k5:
        render_kpi_card("Avg Duration", format_duration_ms(overview.get("average_execution_duration_ms")), "Local mock adapter")

    r1, r2, r3, r4, r5 = st.columns(5)
    with r1:
        render_kpi_card("Completed", str(overview.get("completed_execution_count", 0)), "Simulated succeeded")
    with r2:
        render_kpi_card("Needs Info", str(overview.get("needs_info_count", 0)), "Ambiguous / incomplete")
    with r3:
        render_kpi_card("Rejected", str(overview.get("rejected_count", 0)), "Denied by assignee")
    with r4:
        render_kpi_card("Approval Rate", format_rate(overview.get("approval_rate")), "Approved / Decided")
    with r5:
        render_kpi_card("Retry Recovery", format_rate(failures.get("retry_recovery_rate")), "Recovered / Logical fail")

    # ── Operational Analytics Charts ──────────────────────────────────────
    left, right = st.columns([1.35, 1])
    with left:
        render_section_label("Workflow Funnel", tag="CURRENT VS. HISTORICAL DISTINCT")
        with st.container(border=True):
            funnel_chart = build_funnel_chart(
                funnel.get("current_state_counts") or {},
                funnel.get("historical_event_counts") or {},
            )
            if funnel_chart is not None:
                st.altair_chart(funnel_chart, width="stretch")
            else:
                render_empty_state("No Funnel Data", "No requests recorded in the selected UTC window.")
            st.caption(
                "Current State partitions requests by latest status. Historical counts distinct "
                "requests that reached each audited stage (non-additive)."
            )

    with right:
        render_section_label("Category Volume", tag="DETERMINISTIC CLASSIFIER")
        with st.container(border=True):
            cat_chart = build_category_chart(cat_items)
            if cat_chart is not None:
                st.altair_chart(cat_chart, width="stretch")
            else:
                render_empty_state("No Category Data", "No categorized requests in the selected window.")
            st.caption("Categories assigned by backend deterministic rules.")

    left2, right2 = st.columns([1.15, 1])
    with left2:
        render_section_label("Integration Health", tag="SIMULATED ONLY")
        with st.container(border=True):
            integ_items = integrations.get("integrations") or []
            integ_chart = build_integration_outcomes_chart(integ_items)
            if integ_chart is not None:
                st.altair_chart(integ_chart, width="stretch")
            else:
                render_empty_state("No Execution Attempts", "No simulated adapter attempts recorded in this window.")
            if integ_items:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Adapter": i.get("integration_name"),
                                "Category": format_category(i.get("category")),
                                "Attempts": i.get("total_attempts", 0),
                                "OK": i.get("successful_attempts", 0),
                                "Fail": i.get("failed_attempts", 0),
                                "Fail Rate": format_rate(i.get("failure_rate")),
                                "Avg": format_duration_ms(i.get("average_duration_ms")),
                            }
                            for i in integ_items
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )

    with right2:
        render_section_label("Failure & Recovery", tag="RETRY TELEMETRY")
        with st.container(border=True):
            fail_chart = build_failure_breakdown_chart(failures)
            if fail_chart is not None:
                st.altair_chart(fail_chart, width="stretch")
            else:
                render_empty_state("No Failures Recorded", "Zero failed execution attempts in this UTC window.")
            codes = failures.get("failure_codes") or {}
            if codes:
                st.dataframe(
                    pd.DataFrame([{"Failure Code": k, "Count": v} for k, v in codes.items()]),
                    width="stretch",
                    hide_index=True,
                )

    # ── Guardrail & Workflow Activity Feed (real audit API) ───────────────
    render_section_label("Guardrail & Workflow Activity", tag="LATEST 10 AUDIT EVENTS")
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
            st.dataframe(
                pd.DataFrame(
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
                ),
                width="stretch",
                hide_index=True,
            )
    except ApiClientError as err:
        render_api_error(err, context="Guardrail Activity Feed")
