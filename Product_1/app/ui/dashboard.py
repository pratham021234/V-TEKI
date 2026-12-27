"""RiskRadar Streamlit entrypoint & Executive Overview (The Radar).

Usage:
    streamlit run app/ui/dashboard.py
"""

from __future__ import annotations

import html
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
from app.ui.theme import (
    ANOMALY,
    CASE_STATUS_COLORS,
    CATEGORY_COLORS,
    CRITICAL,
    HIGH,
    INK,
    INK_MUTED,
    LOW,
    MEDIUM,
    QUARANTINE,
    UNASSESSED,
    activity_feed_html,
    apply_plotly_theme,
    hero_metric,
    inject_theme,
    kpi_card,
    page_header,
    proportional_bar_html,
    section_heading,
    temporal_rail_html,
)


st.set_page_config(
    page_title="RiskRadar — Forensic Fraud Risk Investigation",
    page_icon="▣",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Exact internal active_page strings preserved for 100% compatibility
NAV_ITEMS: list[tuple[str, str]] = [
    ("Radar", "Executive Overview"),
    ("Queue", "Investigation Queue"),
    ("Dossier", "Customer Investigation"),
    ("Cases", "Case Management"),
    ("Ingest", "Data Quality & Ingestion"),
    ("Compare", "Model Comparison"),
    ("Analytics", "Risk Analytics"),
    ("Audit", "Case History & Audit"),
    ("Method", "Methodology & Limitations"),
]


def _get_client() -> RiskRadarClient:
    return RiskRadarClient(
        base_url=st.session_state.get("api_base_url", DEFAULT_API_BASE_URL),
        token=st.session_state.get("access_token"),
    )


def _render_shell() -> RiskRadarClient:
    """Compact Forensic Editorial shell: top utility bar, temporal context rail, and workspace dock."""
    client = _get_client()
    api_ok = False
    customer_count: int | None = None
    try:
        health = client.health()
        api_ok = True
        customer_count = health.get("counts", {}).get("customers")
    except ApiError:
        api_ok = False

    user = st.session_state.get("user")
    active_as_of = st.session_state.get("selected_as_of")
    role_badge = f"{user['username'].upper()} · {user['role'].upper()}" if user else "UNAUTHENTICATED"

    # Global Temporal Context Rail (authoritative active cutoff metadata only — no fake slider)
    st.markdown(
        temporal_rail_html(
            active_as_of,
            window_label="SEP 01 – OCT 31, 2026",
            api_ok=api_ok,
            customer_count=customer_count,
            role_label=role_badge,
            show_excluded_tag=bool(active_as_of),
        ),
        unsafe_allow_html=True,
    )

    # Compact Masthead & Auth / API Utility Row
    u_left, u_mid, u_api, u_auth = st.columns([3.4, 3.0, 0.9, 1.5])
    with u_left:
        st.markdown(
            '<div class="rr-wordmark">'
            '<span class="rr-wordmark-title">RiskRadar</span>'
            '<span class="rr-wordmark-sub">Forensic Risk Intelligence · v1.0.0</span>'
            '</div>',
            unsafe_allow_html=True,
        )
    with u_mid:
        if user:
            st.markdown(
                f'<div style="padding-top:0.28rem;font-size:0.78rem;color:{INK_MUTED};">'
                f'Active Session: <b style="color:{INK};">{html.escape(str(user["display_name"]))}</b> '
                f'(<span class="rr-mono">{html.escape(str(user["role"]).upper())}</span>)</div>',
                unsafe_allow_html=True,
            )
    with u_api:
        with st.popover("API", use_container_width=True):
            api_url = st.text_input(
                "Backend API URL",
                value=st.session_state.get("api_base_url", DEFAULT_API_BASE_URL),
                key="shell_api_url",
            )
            st.session_state["api_base_url"] = api_url.rstrip("/")
            if api_ok:
                st.caption(f"Connected · `{customer_count}` customers in SQLite")
            else:
                st.caption("Backend unreachable at configured URL.")
    with u_auth:
        if user:
            if st.button("Sign Out", use_container_width=True, key="shell_sign_out"):
                for k in ["access_token", "user", "last_comparison", "last_p06_comparison"]:
                    st.session_state.pop(k, None)
                st.rerun()
        else:
            if st.button("Methodology →", use_container_width=True, key="shell_method_quick"):
                st.session_state["active_page"] = "Methodology & Limitations"
                st.rerun()

    # Compact Horizontal Workspace Navigation Dock
    current_page = st.session_state.get("active_page", "Executive Overview")
    dock_cols = st.columns(len(NAV_ITEMS))
    for col, (short_label, full_name) in zip(dock_cols, NAV_ITEMS):
        is_active = current_page == full_name
        with col:
            if st.button(
                short_label,
                key=f"nav_{short_label.lower()}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
                help=full_name,
            ):
                if current_page != full_name:
                    st.session_state["active_page"] = full_name
                    st.rerun()
            if is_active:
                st.markdown('<div class="rr-nav-active"></div>', unsafe_allow_html=True)

    st.markdown('<div class="rr-dock-rule"></div>', unsafe_allow_html=True)
    return _get_client()


def _render_sign_in(client: RiskRadarClient) -> None:
    page_header(
        "Authentication Required",
        "Sign in with a seeded Analyst or Administrator account to access the RiskRadar forensic workstation.",
        kicker="ACCESS CONTROL · BEARER JWT",
        meta="PUBLIC ACCESS: METHODOLOGY",
    )
    c_form, c_info = st.columns([1.05, 1.35])
    with c_form:
        with st.form("login_form"):
            st.markdown("#### Sign In")
            username = st.text_input("Username", value="admin", help="Seeded users: admin, analyst, analyst2")
            password = st.text_input("Password", type="password")
            if st.form_submit_button("Sign In", type="primary", use_container_width=True):
                try:
                    resp = client.login(username.strip(), password)
                    st.session_state["access_token"] = resp["access_token"]
                    st.session_state["user"] = resp["user"]
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.message)
        st.caption("Demo accounts are configured in your local `.env` (template: `.env.example`).")
    with c_info:
        st.markdown(
            '<div class="rr-card" style="border-top-width:3px;">'
            '<div class="rr-kpi-label">ROLE-BASED AUTHORIZATION MATRIX</div>'
            '<p style="font-size:0.86rem;line-height:1.55;margin:0.45rem 0 0 0;">'
            'RiskRadar enforces backend authorization (<code>Authorization: Bearer &lt;token&gt;</code>) on every operational endpoint.<br/><br/>'
            '<b>Analyst</b> (<code>analyst</code>, <code>analyst2</code>): Read radar &amp; analytics, triage queue, inspect customer dossiers, compare rules vs Isolation Forest, manage permitted cases.<br/><br/>'
            '<b>Administrator</b> (<code>admin</code>): All Analyst capabilities plus run ingestion, trigger batch scoring, train anomaly models, inspect quarantine records, reopen cases, and view system audit logs.'
            '</p></div>',
            unsafe_allow_html=True,
        )
        st.info("You can open **Method** (Methodology & Limitations) in the dock above without signing in.")


def _render_overview(client: RiskRadarClient) -> None:
    try:
        data = client.overview(as_of=st.session_state.get("selected_as_of"))
    except ApiError as exc:
        page_header("The Radar", "Executive operational risk overview.", kicker="LENS 01 · EXECUTIVE OVERVIEW")
        st.error(f"Could not load dashboard metrics from backend: {exc.message}")
        return

    page_header(
        "The Radar",
        "Morning operational summary: \"As of now, which customers deserve review first, and why?\"",
        kicker="LENS 01 · EXECUTIVE OVERVIEW",
        meta=f"CUTOFF: {data.get('as_of') or 'LATEST'}",
    )

    cutoffs = data.get("available_as_of_cutoffs", [])
    if cutoffs:
        ct_l, ct_r = st.columns([2.2, 3.8])
        with ct_l:
            sel = st.selectbox(
                "Assessment Cutoff (Point-in-Time UTC)",
                options=cutoffs,
                index=cutoffs.index(data["as_of"]) if data["as_of"] in cutoffs else len(cutoffs) - 1,
            )
            if sel != st.session_state.get("selected_as_of"):
                st.session_state["selected_as_of"] = sel
                data = client.overview(as_of=sel)
        with ct_r:
            st.markdown(
                f'<div class="rr-disclaimer" style="margin-top:1.45rem;padding:0.46rem 0.8rem;">'
                f'<b>Live SQLite state via FastAPI.</b> Unassessed accounts are separated from Low risk. '
                f'Scores are prioritization indices (0–100), not fraud probabilities.</div>',
                unsafe_allow_html=True,
            )

    if not data["data_ready"]:
        st.warning("Database is empty. Sign in as **admin** and run ingestion from **Data Quality & Ingestion**.")
        return
    if not data["scoring_ready"]:
        st.info("Data is ingested, but risk scoring has not run yet. Trigger batch scoring from **Data Quality & Ingestion**.")

    kpis = data["kpis"]
    dq = data.get("data_quality_summary", {})

    # Asymmetric Editorial Hero Row (NOT uniform SaaS cards)
    h1, h2, h3, h4 = st.columns([1.65, 1.1, 1.1, 1.45])
    with h1:
        hero_metric(
            "Assessed Customers",
            kpis["customers_assessed"],
            f"Of {kpis['total_customers']} total accounts · Unassessed: {kpis.get('unassessed_customers', 0)}",
            accent=INK,
        )
    with h2:
        hero_metric(
            "Critical Risk",
            kpis["critical_priority"],
            "Score 80–100 · Immediate review",
            accent=CRITICAL,
            compact=True,
        )
    with h3:
        hero_metric(
            "High Risk",
            kpis["high_priority"],
            "Score 60–79 · Priority review",
            accent=HIGH,
            compact=True,
        )
    with h4:
        s1, s2 = st.columns(2)
        with s1:
            kpi_card("Open Cases", kpis["open_investigations"], "Active load", accent=ANOMALY)
            kpi_card("Pending Review", kpis.get("pending_review_cases", 0), "Awaiting QA", accent=INK_MUTED)
        with s2:
            kpi_card("Overdue", kpis.get("overdue_cases", 0), "Past SLA", accent=CRITICAL if kpis.get("overdue_cases", 0) else LOW)
            kpi_card("Quarantined", kpis["quarantined_records"], f"Runs: {kpis['total_ingestion_runs']}", accent=QUARANTINE)

    # Proportional Horizontal Stacked Risk Bar (Low / Medium / High / Critical / Unassessed)
    dist = data["risk_distribution"]
    st.markdown(proportional_bar_html(dist, title="Population Risk Stratification (Exact Persisted Counts)"), unsafe_allow_html=True)

    # Secondary Row: Velocity / Snapshot Trend & Case Status Distribution
    c_trend, c_status = st.columns([1.45, 1.0])
    with c_trend:
        trend = data.get("risk_trend", [])
        if trend and data.get("trend_sufficient", len(trend) >= 2):
            t_df = pd.DataFrame(trend)
            fig_tr = go.Figure()
            for cat in ["low", "medium", "high", "critical", "unassessed"]:
                fig_tr.add_trace(
                    go.Scatter(
                        x=t_df["as_of"],
                        y=t_df[cat] if cat in t_df.columns else [0] * len(t_df),
                        mode="lines+markers",
                        name=cat.title(),
                        line=dict(color=CATEGORY_COLORS[cat], width=2.0),
                        marker=dict(size=6, line=dict(width=1, color="#FFFFFF")),
                    )
                )
            apply_plotly_theme(
                fig_tr,
                title="Deduplicated Risk-Assessment Snapshots Over Time",
                height=310,
                xaxis_title="As-Of Cutoff (UTC)",
                yaxis_title="Customers",
            )
            st.plotly_chart(fig_tr, use_container_width=True)
        else:
            st.info(data.get("trend_note") or "Historical cutoffs will appear after batch scoring with history enabled.")

    with c_status:
        cs_counts = data.get("investigation_status_counts", {})
        ordered_cs = ["OPEN", "IN_PROGRESS", "PENDING_INFORMATION", "ESCALATED", "PENDING_REVIEW", "RESOLVED", "CLOSED"]
        cs_df = pd.DataFrame([{"Status": s, "Cases": cs_counts.get(s, 0)} for s in ordered_cs])
        fig_cs = px.bar(
            cs_df,
            x="Cases",
            y="Status",
            orientation="h",
            color="Status",
            color_discrete_map=CASE_STATUS_COLORS,
        )
        fig_cs.update_layout(yaxis={"categoryorder": "array", "categoryarray": list(reversed(ordered_cs)), "title": ""})
        apply_plotly_theme(fig_cs, title="Case Lifecycle Distribution", height=310, xaxis_title="Cases", show_legend=False)
        st.plotly_chart(fig_cs, use_container_width=True)

    # Operational Workload & Reason Codes Row
    c_wl, c_rc = st.columns([1.15, 1.0])
    with c_wl:
        section_heading("Operational Workload & SLA", "ELAPSED CALENDAR HOURS · UTC")
        wl = data.get("workload_summary", {})
        w1, w2, w3, w4, w5 = st.columns(5)
        w1.metric("Unassigned", wl.get("unassigned_active_cases", 0))
        w2.metric("Overdue", wl.get("overdue_cases", 0))
        w3.metric("At Risk", wl.get("at_risk_cases", 0))
        w4.metric("Avg Age (h)", f"{wl['avg_case_age_hours']:.1f}" if wl.get("avg_case_age_hours") is not None else "N/A")
        w5.metric("Avg Res (h)", f"{wl['avg_resolution_hours']:.1f}" if wl.get("avg_resolution_hours") is not None else "N/A")
        if wl.get("cases_by_assignee"):
            st.dataframe(pd.DataFrame(wl["cases_by_assignee"]), use_container_width=True, hide_index=True)
    with c_rc:
        section_heading("Triggered Reason Codes", "LATEST CUTOFF")
        reasons = data.get("top_reason_codes", [])
        if reasons:
            rc_df = pd.DataFrame(reasons)
            fig_rc = px.bar(
                rc_df,
                x="count",
                y="reason_code",
                orientation="h",
                color_discrete_sequence=[LOW],
            )
            fig_rc.update_layout(yaxis={"categoryorder": "total ascending", "title": ""})
            apply_plotly_theme(fig_rc, title=None, height=230, xaxis_title="Affected Customers", show_legend=False)
            st.plotly_chart(fig_rc, use_container_width=True)
        else:
            st.info("No risk reasons triggered at this cutoff.")

    # Bottom Editorial Row: Airlock Status & Forensic Activity Feed
    b_dq, b_act = st.columns([1.0, 1.35])
    with b_dq:
        section_heading("Data Quality & Ingestion", dq.get("latest_run_id") or "NO RUNS")
        if dq.get("latest_run_id"):
            st.markdown(
                f'<div class="rr-card" style="border-top-color:{QUARANTINE if dq.get("current_quarantine_count", 0) else LOW};">'
                f'<div class="rr-kpi-label">LATEST RUN · <span style="color:{INK};">{html.escape(str(dq["latest_run_id"]))}</span> · {html.escape(str(dq["latest_status"]).upper())}</div>'
                f'<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:0.55rem;margin-top:0.5rem;" class="rr-mono">'
                f'  <div><div style="font-size:0.65rem;color:{INK_MUTED};">RECEIVED</div><div style="font-size:1.15rem;font-weight:700;">{dq.get("records_received", 0)}</div></div>'
                f'  <div><div style="font-size:0.65rem;color:{INK_MUTED};">INSERTED</div><div style="font-size:1.15rem;font-weight:700;color:{LOW};">{dq.get("records_inserted", 0)}</div></div>'
                f'  <div><div style="font-size:0.65rem;color:{INK_MUTED};">NORMALIZED</div><div style="font-size:1.15rem;font-weight:700;">{dq.get("records_normalized", 0)}</div></div>'
                f'  <div><div style="font-size:0.65rem;color:{INK_MUTED};">DUPES SKIP</div><div style="font-size:1.05rem;font-weight:600;">{dq.get("duplicates_skipped", 0)}</div></div>'
                f'  <div><div style="font-size:0.65rem;color:{INK_MUTED};">RUN QUAR.</div><div style="font-size:1.05rem;font-weight:600;color:{QUARANTINE};">{dq.get("run_quarantined", 0)}</div></div>'
                f'  <div><div style="font-size:0.65rem;color:{INK_MUTED};">DB QUAR.</div><div style="font-size:1.05rem;font-weight:600;color:{QUARANTINE};">{dq.get("current_quarantine_count", 0)}</div></div>'
                f'</div></div>',
                unsafe_allow_html=True,
            )
            if st.button("Open Data Quality & Quarantine Screen →", use_container_width=True):
                st.session_state["active_page"] = "Data Quality & Ingestion"
                st.rerun()
        else:
            st.info("No ingestion runs recorded yet.")

    with b_act:
        section_heading("Recent Forensic Activity", f"SCOPE: {str(data.get('activity_scope', 'scoped')).upper()}")
        audits = data.get("recent_audit_events", [])
        if audits:
            st.markdown(activity_feed_html(audits), unsafe_allow_html=True)
        else:
            st.caption("No recent activity events available for your role.")


def main() -> None:
    inject_theme()
    client = _render_shell()
    page = st.session_state.get("active_page", "Executive Overview")

    # Methodology page is public even before sign-in
    if page == "Methodology & Limitations":
        methodology.render(client)
        return

    if not st.session_state.get("access_token"):
        _render_sign_in(client)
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
