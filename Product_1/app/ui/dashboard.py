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

from app.ui import cases, customer_detail, data_quality, investigation_history, methodology, model_comparison, queue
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
    r1, r2, r3, r4, r5, r6 = st.columns(6)
    with r1:
        kpi_card("Assessed", kpis["customers_assessed"], f"of {kpis['total_customers']} customers")
    with r2:
        kpi_card("Critical", kpis["critical_priority"], "Score 80–100", accent=CATEGORY_COLORS["critical"])
    with r3:
        kpi_card("High Priority", kpis["high_priority"], "Score 60–79", accent=CATEGORY_COLORS["high"])
    with r4:
        kpi_card("Open Cases", kpis["open_investigations"], "Open + under review", accent="#2563EB")
    with r5:
        kpi_card("Ingestion Runs", kpis["total_ingestion_runs"], "Tracked runs")
    with r6:
        kpi_card("Quarantined", kpis["quarantined_records"], "Traceable invalid rows", accent="#D97706")

    st.markdown(
        '<div class="rr-disclaimer"><b>All metrics originate from live SQLite queries via FastAPI.</b> '
        'Risk scores are deterministic investigation prioritization indices (0–100), not fraud probabilities.</div>',
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns([1, 1.4])
    with c1:
        dist = data["risk_distribution"]
        d_df = pd.DataFrame([{"Category": k.title(), "Count": dist.get(k, 0)} for k in ["critical", "high", "medium", "low"]])
        fig_d = px.pie(
            d_df,
            names="Category",
            values="Count",
            hole=0.55,
            color="Category",
            color_discrete_map={
                "Critical": CATEGORY_COLORS["critical"],
                "High": CATEGORY_COLORS["high"],
                "Medium": CATEGORY_COLORS["medium"],
                "Low": CATEGORY_COLORS["low"],
            },
            title="Risk Priority Distribution",
            height=320,
        )
        fig_d.update_layout(margin=dict(l=10, r=10, t=40, b=10), paper_bgcolor="white")
        st.plotly_chart(fig_d, use_container_width=True)

    with c2:
        trend = data.get("risk_trend", [])
        if trend:
            t_df = pd.DataFrame(trend)
            fig_tr = go.Figure()
            for cat in ["low", "medium", "high", "critical"]:
                fig_tr.add_trace(go.Scatter(
                    x=t_df["as_of"],
                    y=t_df[cat],
                    mode="lines+markers",
                    stackgroup="one",
                    name=cat.title(),
                    line=dict(color=CATEGORY_COLORS[cat]),
                ))
            fig_tr.update_layout(
                title="Population Risk Trend Across Historical Cutoffs",
                xaxis_title="As-Of Cutoff (UTC)",
                yaxis_title="Customers",
                height=320,
                plot_bgcolor="white",
                paper_bgcolor="white",
                margin=dict(l=10, r=10, t=40, b=10),
            )
            st.plotly_chart(fig_tr, use_container_width=True)
        else:
            st.info("Historical cutoffs will appear after batch scoring with history enabled.")

    c3, c4 = st.columns([1.4, 1])
    with c3:
        daily = data.get("daily_activity", [])
        if daily:
            da_df = pd.DataFrame(daily)
            fig_da = go.Figure()
            fig_da.add_trace(go.Bar(x=da_df["date"], y=da_df["logins"], name="Logins", marker_color="#3B82F6"))
            fig_da.add_trace(go.Bar(x=da_df["date"], y=da_df["transactions"], name="Transactions", marker_color="#0F172A"))
            fig_da.update_layout(
                barmode="group",
                title="Daily Normalized Activity Volume",
                height=290,
                plot_bgcolor="white",
                paper_bgcolor="white",
                margin=dict(l=10, r=10, t=40, b=10),
            )
            st.plotly_chart(fig_da, use_container_width=True)

    with c4:
        reasons = data.get("top_reason_codes", [])
        if reasons:
            rc_df = pd.DataFrame(reasons)
            fig_rc = px.bar(
                rc_df,
                x="count",
                y="reason_code",
                orientation="h",
                title="Triggered Reason Codes",
                height=290,
                color_discrete_sequence=["#1E3A8A"],
            )
            fig_rc.update_layout(
                yaxis={"categoryorder": "total ascending", "title": ""},
                xaxis_title="Customers Triggered",
                plot_bgcolor="white",
                paper_bgcolor="white",
                margin=dict(l=10, r=10, t=40, b=10),
            )
            st.plotly_chart(fig_rc, use_container_width=True)
        else:
            st.info("No risk reasons triggered at this cutoff.")

    # Latest run & audit snapshot
    b1, b2 = st.columns(2)
    with b1:
        st.markdown("#### Latest Ingestion Run")
        lr = data.get("latest_ingestion_run")
        if lr:
            s = lr.get("summary", {})
            st.markdown(
                f'<div class="rr-card">'
                f'<b>{lr["run_id"]}</b> · Status: <b>{lr["status"].upper()}</b> · '
                f'Started: <code>{lr["started_at"]}</code><br/>'
                f'Inserted: <b>{s.get("total_inserted", 0)}</b> · '
                f'Duplicates skipped: <b>{s.get("duplicates_skipped", 0)}</b> · '
                f'Quarantined: <b>{s.get("quarantined_records", 0)}</b>'
                f"</div>",
                unsafe_allow_html=True,
            )
    with b2:
        st.markdown("#### Recent Audit Events")
        audits = data.get("recent_audit_events", [])
        if audits:
            st.dataframe(
                pd.DataFrame(audits)[["created_at", "action", "actor", "status"]],
                use_container_width=True,
                hide_index=True,
                height=180,
            )
        else:
            st.caption("Full audit history is visible to Administrator accounts.")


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
