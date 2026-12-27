"""Investigation Queue — Prioritized Case Ledger (Forensic Editorial)."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import (
    CATEGORY_COLORS,
    INK,
    INK_MUTED,
    badge_html,
    page_header,
    score_gauge_html,
    section_heading,
)


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val))


def render(client: RiskRadarClient) -> None:
    page_header(
        "Investigation Queue",
        "Prioritized, filterable, deterministically ordered review ledger sourced strictly from /api/v1/risk/queue.",
        kicker="LENS 02 · CASE PRIORITIZATION LEDGER",
        meta="METHOD: risk-rules-v1.0",
    )

    as_of_default = st.session_state.get("selected_as_of")

    # Compact typographic quick-filter rail (maps strictly to existing backend filter params)
    quick = st.session_state.get("queue_quick_lens", "ALL")
    qcols = st.columns([0.8, 1.0, 0.85, 1.15, 4.2])
    lens_defs = [
        ("ALL", "ALL"),
        ("CRITICAL", "CRITICAL"),
        ("HIGH", "HIGH"),
        ("UNREVIEWED", "UNREVIEWED"),
    ]
    for col, (lens_key, lens_label) in zip(qcols[:4], lens_defs):
        active = quick == lens_key
        with col:
            if st.button(
                lens_label,
                key=f"qlens_{lens_key.lower()}",
                type="primary" if active else "secondary",
                use_container_width=True,
            ):
                st.session_state["queue_quick_lens"] = lens_key
                st.session_state["queue_page_num"] = 0
                if lens_key == "ALL":
                    st.session_state["q_cats"] = []
                    st.session_state["q_inv_status"] = ""
                elif lens_key == "CRITICAL":
                    st.session_state["q_cats"] = ["critical"]
                    st.session_state["q_inv_status"] = ""
                elif lens_key == "HIGH":
                    st.session_state["q_cats"] = ["high"]
                    st.session_state["q_inv_status"] = ""
                elif lens_key == "UNREVIEWED":
                    st.session_state["q_cats"] = []
                    st.session_state["q_inv_status"] = "unassigned"
                st.rerun()
            if active:
                st.markdown('<div class="rr-nav-active"></div>', unsafe_allow_html=True)

    # Full existing filter controls bar (all preserved verbatim)
    with st.expander("Detailed Queue Filters", expanded=False):
        c1, c2, c3, c4, c5 = st.columns([2, 1.8, 1.8, 1.8, 1.5])
        categories = c1.multiselect(
            "Risk Band",
            options=["critical", "high", "medium", "low"],
            key="q_cats",
            placeholder="All bands",
        )
        score_range = c2.slider("Score Range", 0, 100, (0, 100))
        assess_filter = c3.selectbox(
            "Assessment Status",
            options=["", "assessed", "limited", "unassessed"],
            format_func=lambda x: "All coverage" if x == "" else x.title(),
        )
        inv_opts = ["", "unassigned", "open", "under_review", "closed"]
        cur_inv = st.session_state.get("q_inv_status", "")
        if cur_inv not in inv_opts:
            cur_inv = ""
        inv_status = c4.selectbox(
            "Investigation Status",
            options=inv_opts,
            index=inv_opts.index(cur_inv),
            key="q_inv_status",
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

    section_heading(
        "Prioritized Review Ledger",
        f"AS-OF {as_of} · {len(items)} OF {total} ACCOUNTS",
    )

    # Forensic Editorial Ledger Rows (58px min-height, left severity rail, micro-gauge)
    rows_html = [
        '<div class="rr-ledger-row rr-ledger-header">'
        '<span>#</span><span>Customer</span><span>Risk Score</span><span>Band</span>'
        '<span>Primary Reason</span><span>Case Status</span><span>Scored (UTC)</span>'
        '</div>'
    ]
    for r in items:
        cat = (r.get("category") or "low").lower()
        sev_color = CATEGORY_COLORS.get(cat, INK_MUTED)
        legacy_tag = (
            f' <span class="rr-mono" style="font-size:0.65rem;color:{INK_MUTED};border:1px solid #CBC6BA;padding:0.05rem 0.28rem;">LEGACY* 0PT</span>'
            if r.get("legacy_blocked")
            else ""
        )
        assess_tag = (
            f' <span class="rr-mono" style="font-size:0.65rem;color:{INK_MUTED};">[{_esc(r.get("assessment_status", "assessed").upper())}]</span>'
            if r.get("assessment_status", "assessed") != "assessed"
            else ""
        )
        scored_ts = str(r.get("latest_scored_at") or "—").replace("T", " ")[:19]
        case_st = r.get("investigation_status", "unassigned").replace("_", " ").upper()
        rows_html.append(
            f'<div class="rr-ledger-row" style="border-left-color:{sev_color};">'
            f'  <span class="rr-mono" style="color:{INK_MUTED};font-weight:600;">{int(r["priority_rank"]):02d}</span>'
            f'  <span class="rr-mono" style="color:{INK};font-weight:700;">{_esc(r["customer_id"])}</span>'
            f'  <span>{score_gauge_html(r["score"], cat)}</span>'
            f'  <span>{badge_html(cat)}</span>'
            f'  <span style="color:{INK};line-height:1.3;">{_esc(r["primary_reason"])}{legacy_tag}{assess_tag}</span>'
            f'  <span class="rr-mono" style="font-size:0.71rem;color:{INK_MUTED};font-weight:600;">{_esc(case_st)}</span>'
            f'  <span class="rr-mono" style="font-size:0.71rem;color:{INK_MUTED};">{_esc(scored_ts)}</span>'
            f'</div>'
        )
    st.markdown(f'<div class="rr-ledger">{"".join(rows_html)}</div>', unsafe_allow_html=True)

    st.markdown(
        '<div class="rr-disclaimer">* <b>legacy_blocked</b> is displayed strictly as unverified historical context and contributes <b>0 points</b> to risk scoring.</div>',
        unsafe_allow_html=True,
    )

    # Tabular export view preserved cleanly inside expander
    with st.expander("Spreadsheet / Tabular Queue View", expanded=False):
        df = pd.DataFrame(
            [
                {
                    "Rank": r["priority_rank"],
                    "Customer ID": r["customer_id"],
                    "Score": r["score"],
                    "Risk Band": r["category"].upper(),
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
            column_config={"Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f")},
        )

    # Quick-open investigation action (preserved identically)
    section_heading("Open Customer Dossier")
    oc1, oc2, oc3 = st.columns([2.6, 1.15, 1.15])
    selected = oc1.selectbox(
        "Select customer from current page",
        options=[r["customer_id"] for r in items],
        format_func=lambda cid: next(
            f"{r['customer_id']}  —  {r['score']:.0f} / 100 ({r['category'].upper()})  ·  {r['primary_reason']}"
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
    p2.markdown(
        f'<div class="rr-mono" style="text-align:center;padding-top:0.42rem;font-size:0.74rem;color:{INK_MUTED};">'
        f'PAGE {page_num + 1} OF {total_pages} · {total} RECORDS</div>',
        unsafe_allow_html=True,
    )
    if p3.button("Next →", disabled=page_num + 1 >= total_pages, use_container_width=True):
        st.session_state["queue_page_num"] = min(total_pages - 1, page_num + 1)
        st.rerun()
