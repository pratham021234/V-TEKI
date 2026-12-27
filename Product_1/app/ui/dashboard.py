"""RiskRadar Streamlit entrypoint & Executive Overview Dashboard.

Usage:
    streamlit run app/ui/dashboard.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Ensure repo root is importable when launched via `streamlit run app/ui/dashboard.py`
BASE_DIR = Path(__file__).resolve().parent.parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.ui import analytics, cases, customer_detail, data_quality, investigation_history, methodology, model_comparison, queue
from app.ui.api_client import ApiError, DEFAULT_API_BASE_URL, RiskRadarClient
from app.ui.theme import CATEGORY_COLORS, inject_theme, kpi_card, page_header


st.set_page_config(
    page_title="RiskRadar — Fraud Risk Investigation",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _get_client() -> RiskRadarClient:
    return RiskRadarClient(
        base_url=st.session_state.get("api_base_url", DEFAULT_API_BASE_URL),
        token=st.session_state.get("access_token"),
    )


def _render_sidebar() -> RiskRadarClient:
    with st.sidebar:
        st.markdown("### 🛡️ RiskRadar")
        st.caption("Explainable Fraud Risk Investigation")
        st.divider()

        api_url = st.text_input("Backend API URL", value=st.session_state.get("api_base_url", DEFAULT_API_BASE_URL))
        st.session_state["api_base_url"] = api_url.rstrip("/")

        client = _get_client()
        try:
            health = client.health()
            st.markdown(f"🟢 **API Connected** · DB `{health['counts']['customers']}` customers")
        except ApiError:
            st.markdown("🔴 **API Unreachable**")

        st.divider()

        # Real backend authentication (no fake client-side role toggle!)
        user = st.session_state.get("user")
        if not user:
            st.markdown("**Sign In**")
            with st.form("login_form"):
                username = st.text_input("Username", value="admin", help="Demo users: admin, analyst, analyst2")
                password = st.text_input("Password", type="password")
                if st.form_submit_button("Sign In", use_container_width=True):
                    try:
                        resp = client.login(username.strip(), password)
                        st.session_state["access_token"] = resp["access_token"]
                        st.session_state["user"] = resp["user"]
                        st.rerun()
                    except ApiError as exc:
                        st.error(exc.message)
            st.caption("Demo accounts configured in `.env` / `README.md`.")
        else:
            st.markdown(f"**{user['display_name']}**")
            st.caption(f"User: `{user['username']}` · Role: **`{user['role'].upper()}`**")
            if st.button("Sign Out", use_container_width=True):
                for k in ["access_token", "user", "last_comparison"]:
                    st.session_state.pop(k, None)
                st.rerun()

        st.divider()
        pages = [
            "Executive Overview",
            "Risk Analytics",
            "Investigation Queue",
            "Customer Investigation",
            "Case Management",
            "Data Quality & Ingestion",
            "Model Comparison",
            "Case History & Audit",
            "Methodology & Limitations",
        ]
        current_page = st.session_state.get("active_page", pages[0])
        selected_page = st.radio(
            "Navigation",
            options=pages,
            index=pages.index(current_page) if current_page in pages else 0,
            label_visibility="collapsed",
        )
        st.session_state["active_page"] = selected_page

        st.divider()
        st.caption("v1.0.0 · Assessment Build · Live API Data Only")
    return _get_client()


def _render_overview(client: RiskRadarClient) -> None:
    page_header(
        "Risk Overview",
        "Morning operational summary: \"As of now, which customers should we review first, and why?\"",
    )

    try:
        data = client.overview(as_of=st.session_state.get("selected_as_of"))
    except ApiError as exc:
        st.error(f"Could not load dashboard metrics from backend: {exc.message}")
        return

    cutoffs = data.get("available_as_of_cutoffs", [])
    if cutoffs:
        sel = st.selectbox(
            "Assessment Cutoff (Point-in-Time UTC)",
            options=cutoffs,
            index=cutoffs.index(data["as_of"]) if data["as_of"] in cutoffs else len(cutoffs) - 1,
        )
        if sel != st.session_state.get("selected_as_of"):
            st.session_state["selected_as_of"] = sel
            data = client.overview(as_of=sel)

    if not data["data_ready"]:
        st.warning("Database is empty. Sign in as **admin** and run ingestion from **Data Quality & Ingestion**.")
        return
    if not data["scoring_ready"]:
        st.info("Data is ingested, but risk scoring has not run yet. Trigger batch scoring from **Data Quality & Ingestion**.")

    kpis = data["kpis"]
    r1, r2, r3, r4 = st.columns(4)
    with r1:
        kpi_card("Total Customers", kpis["total_customers"], "Persisted accounts")
    with r2:
        kpi_card("Assessed Customers", kpis["customers_assessed"], f"Unassessed: {kpis.get('unassessed_customers', 0)}")
    with r3:
        kpi_card("High Risk", kpis["high_priority"], "Score 60–79", accent=CATEGORY_COLORS["high"])
    with r4:
        kpi_card("Critical Risk", kpis["critical_priority"], "Score 80–100", accent=CATEGORY_COLORS["critical"])

    r5, r6, r7, r8 = st.columns(4)
    with r5:
        kpi_card("Open Cases", kpis["open_investigations"], "Active investigation cases", accent="#2563EB")
    with r6:
        kpi_card("Overdue Cases", kpis.get("overdue_cases", 0), "Past calendar-hr SLA", accent="#DC2626")
    with r7:
        kpi_card("Pending Review", kpis.get("pending_review_cases", 0), "Awaiting QA review", accent="#7C3AED")
    with r8:
        kpi_card("Quarantined Rows", kpis["quarantined_records"], f"Runs: {kpis['total_ingestion_runs']}", accent="#D97706")

    st.markdown(
        '<div class="rr-disclaimer"><b>All metrics originate from live SQLite queries via FastAPI.</b> '
        'Unassessed customers are tracked separately from Low risk. Risk scores are prioritization indices (0–100), not fraud probabilities.</div>',
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns([1, 1.3])
    with c1:
        dist = data["risk_distribution"]
        band_keys = ["critical", "high", "medium", "low", "unassessed"]
        d_df = pd.DataFrame([{"Category": k.title(), "Count": dist.get(k, 0)} for k in band_keys])
        fig_d = px.pie(
            d_df,
            names="Category",
            values="Count",
            hole=0.52,
            color="Category",
            color_discrete_map={
                "Critical": CATEGORY_COLORS["critical"],
                "High": CATEGORY_COLORS["high"],
                "Medium": CATEGORY_COLORS["medium"],
                "Low": CATEGORY_COLORS["low"],
                "Unassessed": "#94A3B8",
            },
            title=f"Risk Distribution (Total Population = {int(d_df['Count'].sum())})",
            height=320,
        )
        fig_d.update_layout(margin=dict(l=10, r=10, t=40, b=10), paper_bgcolor="white")
        st.plotly_chart(fig_d, use_container_width=True)

    with c2:
        cs_counts = data.get("investigation_status_counts", {})
        ordered_cs = ["OPEN", "IN_PROGRESS", "PENDING_INFORMATION", "ESCALATED", "PENDING_REVIEW", "RESOLVED", "CLOSED"]
        cs_df = pd.DataFrame([{"Status": s, "Cases": cs_counts.get(s, 0)} for s in ordered_cs])
        fig_cs = px.bar(
            cs_df,
            x="Status",
            y="Cases",
            title="Investigation Case Status Distribution",
            height=320,
            color_discrete_sequence=["#1E3A8A"],
        )
        fig_cs.update_layout(plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig_cs, use_container_width=True)

    # Operational Workload row
    wl = data.get("workload_summary", {})
    st.markdown("#### Operational Workload & SLA Snapshot")
    w1, w2, w3, w4, w5 = st.columns(5)
    w1.metric("Unassigned Active", wl.get("unassigned_active_cases", 0))
    w2.metric("Overdue", wl.get("overdue_cases", 0))
    w3.metric("Approaching SLA", wl.get("at_risk_cases", 0))
    w4.metric("Avg Case Age (hrs)", f"{wl['avg_case_age_hours']:.1f}" if wl.get("avg_case_age_hours") is not None else "N/A")
    w5.metric("Avg Resolution (hrs)", f"{wl['avg_resolution_hours']:.1f}" if wl.get("avg_resolution_hours") is not None else "N/A")
    if wl.get("cases_by_assignee"):
        st.dataframe(pd.DataFrame(wl["cases_by_assignee"]), use_container_width=True, hide_index=True)

    c3, c4 = st.columns([1.4, 1])
    with c3:
        trend = data.get("risk_trend", [])
        if trend and data.get("trend_sufficient", len(trend) >= 2):
            t_df = pd.DataFrame(trend)
            fig_tr = go.Figure()
            colors_ext = {**CATEGORY_COLORS, "unassessed": "#94A3B8"}
            for cat in ["low", "medium", "high", "critical", "unassessed"]:
                fig_tr.add_trace(go.Scatter(
                    x=t_df["as_of"],
                    y=t_df[cat] if cat in t_df.columns else [0] * len(t_df),
                    mode="lines+markers",
                    stackgroup="one",
                    name=cat.title(),
                    line=dict(color=colors_ext[cat]),
                ))
            fig_tr.update_layout(
                title="Deduplicated Risk-Assessment Snapshots Over Time",
                xaxis_title="As-Of Cutoff (UTC)",
                yaxis_title="Customers",
                height=300,
                plot_bgcolor="white",
                paper_bgcolor="white",
                margin=dict(l=10, r=10, t=40, b=10),
            )
            st.plotly_chart(fig_tr, use_container_width=True)
        else:
            st.info(data.get("trend_note") or "Historical cutoffs will appear after batch scoring with history enabled.")

    with c4:
        reasons = data.get("top_reason_codes", [])
        if reasons:
            rc_df = pd.DataFrame(reasons)
            fig_rc = px.bar(
                rc_df,
                x="count",
                y="reason_code",
                orientation="h",
                title="Triggered Reason Codes (Latest Cutoff)",
                height=300,
                color_discrete_sequence=["#0F766E"],
            )
            fig_rc.update_layout(
                yaxis={"categoryorder": "total ascending", "title": ""},
                xaxis_title="Affected Customers",
                plot_bgcolor="white",
                paper_bgcolor="white",
                margin=dict(l=10, r=10, t=40, b=10),
            )
            st.plotly_chart(fig_rc, use_container_width=True)
        else:
            st.info("No risk reasons triggered at this cutoff.")

    b1, b2 = st.columns(2)
    with b1:
        st.markdown("#### Data Quality & Ingestion Summary")
        dq = data.get("data_quality_summary", {})
        if dq.get("latest_run_id"):
            st.markdown(
                f'<div class="rr-card">'
                f'<b>{dq["latest_run_id"]}</b> · Status: <b>{str(dq["latest_status"]).upper()}</b><br/>'
                f'Received: <b>{dq.get("records_received", 0)}</b> · '
                f'Inserted: <b>{dq.get("records_inserted", 0)}</b> · '
                f'Normalized: <b>{dq.get("records_normalized", 0)}</b><br/>'
                f'Duplicates skipped: <b>{dq.get("duplicates_skipped", 0)}</b> · '
                f'Run quarantined: <b>{dq.get("run_quarantined", 0)}</b> · '
                f'Current quarantine: <b>{dq.get("current_quarantine_count", 0)}</b>'
                f"</div>",
                unsafe_allow_html=True,
            )
            if st.button("Open Data Quality & Quarantine Screen →", use_container_width=True):
                st.session_state["active_page"] = "Data Quality & Ingestion"
                st.rerun()
        else:
            st.info("No ingestion runs recorded yet.")
    with b2:
        st.markdown(f"#### Recent Activity (`{data.get('activity_scope', 'scoped')}`)")
        audits = data.get("recent_audit_events", [])
        if audits:
            st.dataframe(
                pd.DataFrame(audits)[["created_at", "actor", "action", "entity_id", "status"]],
                use_container_width=True,
                hide_index=True,
                height=190,
            )
        else:
            st.caption("No recent activity events available for your role.")


def main() -> None:
    inject_theme()
    client = _render_sidebar()
    page = st.session_state.get("active_page", "Executive Overview")

    # Methodology page is public even before sign-in
    if page == "Methodology & Limitations":
        methodology.render(client)
        return

    if not st.session_state.get("access_token"):
        page_header("RiskRadar — Sign In Required", "Please authenticate via the sidebar using a seeded Analyst or Administrator account.")
        st.info(
            "RiskRadar enforces backend role-based authorization (`Authorization: Bearer <token>`) on all operational endpoints.\n\n"
            "- **Analyst** (`analyst`): View overview, investigation queue, customer details, compare models, open/update investigations.\n"
            "- **Administrator** (`admin`): All Analyst capabilities plus run ingestion, batch scoring, explore quarantine records, and inspect audit logs.\n\n"
            "You can browse **Methodology & Limitations** in the sidebar without signing in."
        )
        return

    if page == "Executive Overview":
        _render_overview(client)
    elif page == "Risk Analytics":
        analytics.render(client)
    elif page == "Investigation Queue":
        queue.render(client)
    elif page == "Customer Investigation":
        customer_detail.render(client)
    elif page == "Case Management":
        cases.render(client)
    elif page == "Data Quality & Ingestion":
        data_quality.render(client)
    elif page == "Model Comparison":
        model_comparison.render(client)
    elif page == "Case History & Audit":
        investigation_history.render(client)


if __name__ == "__main__":
    main()
