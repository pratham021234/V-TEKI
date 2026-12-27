"""Risk Operations Analytics — Synchronized Server-Side Analytics (Forensic Editorial)."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import (
    ANOMALY,
    CATEGORY_COLORS,
    CRITICAL,
    INK,
    INK_MUTED,
    LOW,
    SLA_COLORS,
    UNASSESSED,
    apply_plotly_theme,
    kpi_card,
    page_header,
    section_heading,
)

BAND_COLORS = {**CATEGORY_COLORS, "unassessed": UNASSESSED}


def render(client: RiskRadarClient) -> None:
    page_header(
        "Risk Operations Analytics",
        "Population stratification, reason-code frequency, deduplicated assessment trends, investigation outcomes, and dual SLA compliance — all computed server-side.",
        kicker="OPERATIONS INTELLIGENCE · SYNCHRONIZED FILTERS",
    )

    try:
        base_dist = client.analytics_risk_distribution()
        users_list = [u["username"] for u in client.case_users().get("items", [])]
    except ApiError as exc:
        st.error(f"Could not load analytics metadata: {exc.message}")
        return

    cutoffs = base_dist.get("available_as_of_cutoffs", [])
    with st.expander("Analytical Filters (Synchronized Across Charts & Tables)", expanded=True):
        f1, f2, f3, f4 = st.columns(4)
        as_of_sel = f1.selectbox("As-Of Cutoff (UTC)", options=[""] + cutoffs, index=len(cutoffs) if cutoffs else 0, format_func=lambda x: "Latest" if x == "" else x)
        cat_sel = f2.multiselect("Risk Category", options=["critical", "high", "medium", "low", "unassessed"], default=st.session_state.get("an_cat", []))
        assess_sel = f3.multiselect("Assessment Status", options=["assessed", "limited", "unassessed"], default=st.session_state.get("an_assess", []))
        rc_sel = f4.selectbox(
            "Reason Code",
            options=["", "FAILED_LOGIN_SPIKE", "RAPID_TOPUPS", "SUSPICIOUS_DEVICE_SEQUENCE", "HIGH_TOPUP_AMOUNT", "RAPID_TRANSACTIONS", "SHARED_DEVICE_WITH_SIGNALS"],
            format_func=lambda x: "All rules" if x == "" else x,
        )
        g1, g2, g3, g4, g5 = st.columns([1.4, 1.4, 1.4, 1.4, 1])
        case_st_sel = g1.multiselect("Case Status", options=["OPEN", "IN_PROGRESS", "PENDING_INFORMATION", "ESCALATED", "PENDING_REVIEW", "RESOLVED", "CLOSED"], default=[])
        assignee_sel = g2.selectbox("Assigned Analyst", options=[""] + users_list, format_func=lambda x: "All analysts" if x == "" else x)
        date_from = g3.text_input("Cases From (UTC)", value="", placeholder="e.g. 2026-10-01T00:00:00Z")
        date_to = g4.text_input("Cases To (UTC)", value="", placeholder="e.g. 2026-12-31T23:59:59Z")
        if g5.button("Reset Filters", use_container_width=True):
            for k in ["an_cat", "an_assess"]:
                st.session_state.pop(k, None)
            st.rerun()

    try:
        dist = client.analytics_risk_distribution(
            as_of=as_of_sel or None,
            category=",".join(cat_sel) if cat_sel else None,
            assessment_status=",".join(assess_sel) if assess_sel else None,
            reason_code=rc_sel or None,
        )
        reasons = client.analytics_risk_reasons(
            as_of=as_of_sel or None,
            category=",".join(cat_sel) if cat_sel else None,
            assessment_status=",".join(assess_sel) if assess_sel else None,
            reason_code=rc_sel or None,
        )
        inv = client.analytics_investigations(
            status=",".join(case_st_sel) if case_st_sel else None,
            assigned_to=assignee_sel or None,
            date_from=date_from.strip() or None,
            date_to=date_to.strip() or None,
        )
        sla = client.analytics_sla(
            status=",".join(case_st_sel) if case_st_sel else None,
            assigned_to=assignee_sel or None,
            date_from=date_from.strip() or None,
            date_to=date_to.strip() or None,
        )
    except ApiError as exc:
        st.error(f"Filter validation or query error: {exc.message}")
        return

    st.caption(f"Active filter context — As-Of: `{dist['as_of'] or 'N/A'}` · Method: `{dist['method_version'] or 'N/A'}` · Total customers in DB: **{dist['total_customers']}** · Unassessed kept separate from Low.")

    # Section 1: Risk Population
    section_heading("Risk Population Analytics", f"N = {dist['total_customers']}")
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card("Assessed Customers", dist["customers_assessed"], f"Unassessed: {dist['unassessed_customers']}", accent=INK)
    with k2:
        kpi_card("With Active Case", dist["customers_with_active_case"], "Unique customers (deduplicated)", accent=ANOMALY)
    with k3:
        kpi_card("Without Active Case", dist["customers_without_active_case"], "No non-resolved case", accent=INK_MUTED)
    with k4:
        ov_pct = sla.get("overall_sla_compliance_pct")
        comp_pct = sla.get("completed_sla_compliance_pct", sla.get("sla_compliance_pct"))
        ov_txt = f"{ov_pct:.1f}%" if ov_pct is not None else "N/A"
        comp_txt = f"{comp_pct:.1f}%" if comp_pct is not None else "N/A"
        kpi_card(
            "Overall SLA (Non-Breached)",
            ov_txt,
            f"Completed: {comp_txt} ({sla.get('resolved_within_sla', 0)}/{sla.get('completed_cases_count', 0)}) · Overdue: {sla['overdue']}",
            accent=CRITICAL if sla["overdue"] else LOW,
        )

    c1, c2 = st.columns(2)
    with c1:
        rb_df = pd.DataFrame([{"Band": k.title(), "Count": v, "key": k} for k, v in dist["risk_bands"].items()])
        fig_rb = px.bar(rb_df, x="Band", y="Count", color="key", color_discrete_map=BAND_COLORS)
        apply_plotly_theme(fig_rb, title=f"Risk Band Distribution incl. Unassessed (N = {int(rb_df['Count'].sum())})", height=300, xaxis_title="", yaxis_title="Customers", show_legend=False)
        st.plotly_chart(fig_rb, use_container_width=True)
    with c2:
        h_df = pd.DataFrame(dist["score_histogram"])
        fig_h = px.bar(h_df, x="range", y="count", color_discrete_sequence=[INK])
        apply_plotly_theme(fig_h, title="Risk Score Distribution (Assessed Only)", height=300, xaxis_title="Score Bin", yaxis_title="Customers", show_legend=False)
        st.plotly_chart(fig_h, use_container_width=True)

    # Section 2: Risk Reason Analytics
    section_heading("Reason Code Frequency", f"OF {reasons['assessed_customers']} ASSESSED")
    r_items = reasons.get("items", [])
    if r_items:
        rdf = pd.DataFrame(r_items)
        rc_l, rc_r = st.columns([1.2, 1.3])
        with rc_l:
            fig_r = px.bar(rdf, x="affected_customers", y="label", orientation="h", color_discrete_sequence=[LOW])
            fig_r.update_layout(yaxis={"categoryorder": "total ascending", "title": ""})
            apply_plotly_theme(fig_r, title="Customers Triggered by Rule", height=300, xaxis_title="Customers", show_legend=False)
            st.plotly_chart(fig_r, use_container_width=True)
        with rc_r:
            st.dataframe(
                rdf[["rule_id", "reason_code", "label", "affected_customers", "pct_of_assessed", "total_contribution_points"]],
                use_container_width=True,
                hide_index=True,
                height=290,
            )
    else:
        st.info("No reason-code records match the active filters.")

    # Section 3: Historical Trends
    section_heading("Risk Assessment Activity Over Time", "DEDUPLICATED SNAPSHOTS")
    if dist["trend_sufficient"]:
        t_df = pd.DataFrame(dist["risk_trend"])
        fig_t = go.Figure()
        for k in ["low", "medium", "high", "critical", "unassessed"]:
            fig_t.add_trace(
                go.Scatter(
                    x=t_df["as_of"],
                    y=t_df[k],
                    mode="lines+markers",
                    name=k.title(),
                    line=dict(color=BAND_COLORS[k], width=2.0),
                    marker=dict(size=6, line=dict(width=1, color="#FFFFFF")),
                )
            )
        apply_plotly_theme(fig_t, title="Deduplicated Risk-Assessment Snapshots by Cutoff (UTC)", height=300, xaxis_title="Cutoff (UTC)", yaxis_title="Customers")
        st.plotly_chart(fig_t, use_container_width=True)
        st.caption(dist["trend_note"])
    else:
        st.info(dist["trend_note"])

    # Section 4: Investigation & SLA Analytics
    section_heading("Investigation & SLA Analytics", "ELAPSED CALENDAR HOURS · UTC")
    i1, i2, i3, i4 = st.columns(4)
    i1.metric("Total Cases", inv["total_cases"], f"Unique customers: {inv['unique_customers_with_cases']}")
    i2.metric("Avg Case Age (hrs)", f"{inv['avg_case_age_hours']:.1f}" if inv["avg_case_age_hours"] is not None else "N/A")
    i3.metric("Avg Resolution (hrs)", f"{inv['avg_resolution_hours']:.1f}" if inv["avg_resolution_hours"] is not None else "N/A")
    i4.metric("Reopened / Follow-Up", f"{inv['reopened_cases']} / {inv['follow_up_required_cases']}")

    sl1, sl2 = st.columns(2)
    with sl1:
        sla_df = pd.DataFrame([{"SLA State": k, "Cases": v} for k, v in sla["distribution"].items()])
        fig_sla = px.bar(sla_df, x="SLA State", y="Cases", color="SLA State", color_discrete_map=SLA_COLORS)
        apply_plotly_theme(fig_sla, title="SLA Status Breakdown (Calendar Hours UTC)", height=280, xaxis_title="", yaxis_title="Cases", show_legend=False)
        st.plotly_chart(fig_sla, use_container_width=True)
    with sl2:
        if inv["decisions_by_outcome"]:
            d_df = pd.DataFrame([{"Outcome": k, "Count": v} for k, v in inv["decisions_by_outcome"].items()])
            fig_dec = px.bar(d_df, x="Outcome", y="Count", color_discrete_sequence=[INK_MUTED])
            apply_plotly_theme(fig_dec, title="Recorded Human Decisions (Append-Only)", height=280, xaxis_title="", yaxis_title="Decisions", show_legend=False)
            st.plotly_chart(fig_dec, use_container_width=True)
        else:
            st.info("No human investigation decisions have been recorded for the active filter scope.")

    if inv["cases_by_assignee"]:
        section_heading("Cases by Assigned Analyst")
        st.dataframe(pd.DataFrame(inv["cases_by_assignee"]), use_container_width=True, hide_index=True)
