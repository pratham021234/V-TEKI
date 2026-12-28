"""Compliance Operations Overview page backed strictly by live FastAPI data."""

from __future__ import annotations

from collections import Counter
from typing import Any

import pandas as pd
import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_kpi_tile, render_page_header
from app.ui.components.status import format_label
from app.ui.components.tables import audit_logs_to_dataframe
from app.ui.state import navigate_to


def render_overview(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
    health: dict[str, Any] | None,
) -> None:
    render_page_header(
        "Compliance Overview",
        "Live operational snapshot scoped strictly to the active identity's backend permissions.",
        identity,
        show_demo_notice=True,
    )

    try:
        docs_resp = client.list_documents(limit=100, offset=0)
        obls_resp = client.list_obligations(limit=200, offset=0)
        audit_resp = client.list_audit_logs(limit=10, offset=0)
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    docs = docs_resp.get("items", [])
    doc_total = docs_resp.get("total", 0)
    counts = obls_resp.get("summary_counts", {})
    by_status = counts.get("by_review_status", {})
    by_deadline = counts.get("by_deadline_type", {})

    # Top operational KPI row
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c1:
        render_kpi_tile("Accessible Docs", doc_total, "Authorized in SQL")
    with c2:
        render_kpi_tile("Obligations", counts.get("total", 0), "Mandatory register")
    with c3:
        render_kpi_tile("Pending Review", by_status.get("pending", 0), "Awaiting decision")
    with c4:
        render_kpi_tile("Approved", by_status.get("approved", 0), "Human verified")
    with c5:
        render_kpi_tile("Rejected", by_status.get("rejected", 0), "Retained for audit")
    with c6:
        render_kpi_tile("Clarification", by_status.get("needs_clarification", 0), "Open follow-up")

    st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)

    # Operational distributions (only authorized API data)
    left, right = st.columns(2)
    with left:
        st.markdown('<div class="ri-section-heading">Documents by Access Level</div>', unsafe_allow_html=True)
        level_counts = Counter(str(d.get("access_level", "")).upper() for d in docs)
        if level_counts:
            df_levels = pd.DataFrame(
                [{"Access Level": k, "Documents": v} for k, v in sorted(level_counts.items())]
            )
            st.bar_chart(df_levels.set_index("Access Level"), color="#0F4C81", height=210)
        else:
            st.info("No authorized documents available.")

    with right:
        st.markdown('<div class="ri-section-heading">Obligations by Review Status</div>', unsafe_allow_html=True)
        if by_status:
            df_status = pd.DataFrame(
                [{"Status": format_label(k), "Count": v} for k, v in sorted(by_status.items())]
            )
            st.bar_chart(df_status.set_index("Status"), color="#0F766E", height=210)
        else:
            st.info("No mandatory obligations found for this identity.")

    # Deadline type breakdown + Service health
    d_col, h_col = st.columns([1.4, 1.0])
    with d_col:
        st.markdown('<div class="ri-section-heading">Distinct Deadline Categories</div>', unsafe_allow_html=True)
        if by_deadline:
            dl_rows = [
                {"Category": format_label(k), "Obligations": v}
                for k, v in sorted(by_deadline.items())
            ]
            st.dataframe(pd.DataFrame(dl_rows), use_container_width=True, hide_index=True)
        else:
            st.caption("No obligations with parsed timing expressions in current scope.")

    with h_col:
        st.markdown('<div class="ri-section-heading">Quick Workflows</div>', unsafe_allow_html=True)
        if st.button("Open Document Library", use_container_width=True):
            navigate_to(st.session_state, "Documents")
            st.rerun()
        if st.button("Review Obligation Register", use_container_width=True):
            navigate_to(st.session_state, "Obligation Register")
            st.rerun()
        if st.button("Ask Regulatory Assistant", type="primary", use_container_width=True):
            navigate_to(st.session_state, "Regulatory Assistant")
            st.rerun()
        if health:
            st.caption(
                f"Service: {health.get('status', 'unknown').upper()} · "
                f"DB: {'Connected' if health.get('database_connected') else 'Unavailable'} · "
                f"Search: {'SQLite FTS5' if health.get('fts5_available') else 'SQL Fallback'}"
            )

    # Recent activity from authorized audit logs
    st.markdown('<div class="ri-section-heading">Recent Authorized Activity</div>', unsafe_allow_html=True)
    recent_items = audit_resp.get("items", [])
    if recent_items:
        st.dataframe(
            audit_logs_to_dataframe(recent_items),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No audit events recorded for this identity yet.")
