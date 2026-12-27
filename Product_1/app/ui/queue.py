"""Screen 2 — Prioritized Investigation Queue."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import badge_html, page_header


def render(client: RiskRadarClient) -> None:
    page_header(
        "Investigation Queue",
        "Prioritized, filterable, deterministically ordered review queue sourced strictly from /api/v1/risk/queue.",
    )

    as_of_default = st.session_state.get("selected_as_of")

    # Controls bar
    with st.container():
        c1, c2, c3, c4, c5 = st.columns([2, 1.8, 1.8, 1.8, 1.5])
        categories = c1.multiselect(
            "Risk Band",
            options=["critical", "high", "medium", "low"],
            default=[],
            placeholder="All bands",
        )
        score_range = c2.slider("Score Range", 0, 100, (0, 100))
        assess_filter = c3.selectbox(
            "Assessment Status",
            options=["", "assessed", "limited", "unassessed"],
            format_func=lambda x: "All coverage" if x == "" else x.title(),
        )
        inv_status = c4.selectbox(
            "Investigation Status",
            options=["", "unassigned", "open", "under_review", "closed"],
            format_func=lambda x: "All statuses" if x == "" else x.replace("_", " ").title(),
        )
        sort_by = c5.selectbox(
            "Sort Order",
            options=["score_desc", "latest_activity", "oldest_unreviewed"],
            format_func=lambda x: {
                "score_desc": "Band & Score Desc",
                "latest_activity": "Latest Activity",
                "oldest_unreviewed": "Oldest Unreviewed",
            }[x],
        )

    s1, s2, s3 = st.columns([2.2, 1.6, 1.6])
    search_cid = s1.text_input("Search Customer ID", placeholder="e.g. CUST-1001")
    min_activity = s2.number_input("Min Prior Events", min_value=0, max_value=500, value=0, step=1)
    include_unassessed = s3.checkbox("Include unassessed customers", value=False)

    page_size = 25
    page_num = int(st.session_state.get("queue_page_num", 0))

    try:
        resp = client.queue(
            as_of=as_of_default,
            category=",".join(categories) if categories else None,
            assessment_status=assess_filter or None,
            include_unassessed=include_unassessed,
            search=search_cid.strip() or None,
            min_score=float(score_range[0]),
            max_score=float(score_range[1]),
            investigation_status=inv_status or None,
            min_activity=int(min_activity),
            sort_by=sort_by,
            offset=page_num * page_size,
            limit=page_size,
        )
    except ApiError as exc:
        st.error(f"Failed to load investigation queue: {exc.message}")
        return

    items = resp.get("items", [])
    total = resp.get("total", 0)
    as_of = resp.get("as_of")

    if total == 0:
        st.info("No customers match the current filters or scoring has not been executed yet.")
        return

    st.caption(f"As-of cutoff: `{as_of}` · Showing **{len(items)}** of **{total}** matching customers · Method: `risk-rules-v1.0`")

    band_markers = {"critical": "▲ CRITICAL", "high": "◆ HIGH", "medium": "● MEDIUM", "low": "○ LOW"}
    df = pd.DataFrame(
        [
            {
                "Rank": r["priority_rank"],
                "Customer ID": r["customer_id"],
                "Score": r["score"],
                "Risk Band": band_markers.get(r["category"], r["category"].upper()),
                "Assessment": r.get("assessment_status", "assessed").title(),
                "Top Reason": r["primary_reason"],
                "Scored At": r.get("latest_scored_at") or "—",
                "Case Status": r["investigation_status"].replace("_", " ").title(),
                "Legacy Blocked*": "Yes (0 pts)" if r["legacy_blocked"] else "No",
            }
            for r in items
        ]
    )

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
        },
    )
    st.markdown(
        '<div class="rr-disclaimer">* <b>legacy_blocked</b> is displayed strictly as unverified historical context and contributes <b>0 points</b> to risk scoring.</div>',
        unsafe_allow_html=True,
    )

    # Quick-open investigation action
    st.markdown("#### Open Customer Investigation")
    oc1, oc2, oc3 = st.columns([2.6, 1.1, 1.1])
    selected = oc1.selectbox(
        "Select customer from current page",
        options=[r["customer_id"] for r in items],
        format_func=lambda cid: next(
            f"{r['customer_id']}  —  Score {r['score']:.0f} ({r['category'].upper()})  ·  {r['primary_reason']}"
            for r in items
            if r["customer_id"] == cid
        ),
        label_visibility="collapsed",
    )
    if oc2.button("Investigate Customer →", type="primary", use_container_width=True):
        st.session_state["selected_customer_id"] = selected
        st.session_state["active_page"] = "Customer Investigation"
        st.rerun()
    if oc3.button("Open Case →", use_container_width=True):
        row_obj = next((r for r in items if r["customer_id"] == selected), None)
        st.session_state["case_prefill_customer_id"] = selected
        if row_obj and row_obj.get("snapshot_id"):
            st.session_state["case_prefill_risk_snapshot_id"] = row_obj["snapshot_id"]
        st.session_state["case_prefill_source_type"] = "RISK_QUEUE"
        st.session_state["active_page"] = "Case Management"
        st.rerun()

    # Pagination controls
    total_pages = max(1, (total + page_size - 1) // page_size)
    p1, p2, p3 = st.columns([1, 2, 1])
    if p1.button("← Previous", disabled=page_num <= 0, use_container_width=True):
        st.session_state["queue_page_num"] = max(0, page_num - 1)
        st.rerun()
    p2.markdown(f"<div style='text-align:center;padding-top:0.4rem;'>Page {page_num + 1} of {total_pages}</div>", unsafe_allow_html=True)
    if p3.button("Next →", disabled=page_num + 1 >= total_pages, use_container_width=True):
        st.session_state["queue_page_num"] = min(total_pages - 1, page_num + 1)
        st.rerun()
