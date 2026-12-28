"""Searchable, filterable, paginated Mandatory Obligation Register page."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.components.tables import obligations_to_dataframe
from app.ui.state import navigate_to

PAGE_SIZE = 10


def render_obligation_register(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    render_page_header(
        "Obligation Register",
        "Mandatory requirements and prohibitions only. Permissions and guidance are excluded from this register.",
        identity,
    )

    try:
        docs_resp = client.list_documents(limit=50, offset=0)
        doc_ids = [d["document_id"] for d in docs_resp.get("items", [])]
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    r1, r2, r3, r4 = st.columns(4)
    with r1:
        doc_filter = st.selectbox(
            "Document",
            options=["All"] + doc_ids,
            key="obl_filter_doc",
        )
    with r2:
        type_filter = st.selectbox(
            "Obligation Type",
            options=["All", "requirement", "prohibition"],
            format_func=lambda v: "All Types" if v == "All" else format_label(v),
            key="obl_filter_type",
        )
    with r3:
        dl_filter = st.selectbox(
            "Deadline Category",
            options=["All", "response_deadline", "minimum_retention", "periodic_interval", "absolute_date"],
            format_func=lambda v: "All Categories" if v == "All" else format_label(v),
            key="obl_filter_dl",
        )
    with r4:
        status_filter = st.selectbox(
            "Review Status",
            options=["All", "pending", "approved", "rejected", "needs_clarification"],
            format_func=lambda v: "All Statuses" if v == "All" else format_label(v),
            key="obl_filter_status",
        )

    r5, r6, r7, r8 = st.columns(4)
    with r5:
        conf_filter = st.selectbox(
            "Confidence Level",
            options=["All", "high", "medium", "low"],
            format_func=lambda v: "All Levels" if v == "All" else format_label(v),
            key="obl_filter_conf",
        )
    with r6:
        req_review_filter = st.selectbox(
            "Review Required",
            options=["All", "Yes", "No"],
            key="obl_filter_req",
        )
    with r7:
        sort_by = st.selectbox(
            "Sort By",
            options=["obligation_id", "document_id", "confidence", "review_status", "deadline_type"],
            format_func=format_label,
            key="obl_sort_by",
        )
    with r8:
        sort_order = st.selectbox(
            "Order",
            options=["asc", "desc"],
            format_func=lambda v: "Ascending" if v == "asc" else "Descending",
            key="obl_sort_order",
        )

    offset = int(st.session_state.get("obl_page_offset", 0))
    req_bool = True if req_review_filter == "Yes" else (False if req_review_filter == "No" else None)

    try:
        resp = client.list_obligations(
            document_id=None if doc_filter == "All" else doc_filter,
            obligation_type=None if type_filter == "All" else type_filter,
            deadline_type=None if dl_filter == "All" else dl_filter,
            review_status=None if status_filter == "All" else status_filter,
            confidence_level=None if conf_filter == "All" else conf_filter,
            review_required=req_bool,
            sort_by=sort_by,
            sort_order=sort_order,
            limit=PAGE_SIZE,
            offset=offset,
        )
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    items: list[dict[str, Any]] = resp.get("items", [])
    total: int = resp.get("total", 0)
    counts = resp.get("summary_counts", {})

    if offset >= total and total > 0:
        st.session_state["obl_page_offset"] = 0
        st.rerun()

    st.caption(
        f"Showing **{len(items)}** of **{total}** authorized obligation(s) · "
        f"Requirements: {counts.get('by_type', {}).get('requirement', 0)} · "
        f"Prohibitions: {counts.get('by_type', {}).get('prohibition', 0)} · "
        f"With Timing: {counts.get('with_deadline_count', 0)}"
    )

    if not items:
        st.info("No obligations match the selected filters within your access scope.")
        return

    st.dataframe(obligations_to_dataframe(items), use_container_width=True, hide_index=True)

    # Pagination controls
    p1, p2, p3 = st.columns([1, 2, 1])
    with p1:
        if st.button("← Previous", disabled=(offset == 0), key="obl_prev_btn"):
            st.session_state["obl_page_offset"] = max(0, offset - PAGE_SIZE)
            st.rerun()
    with p2:
        start_num = offset + 1
        end_num = min(offset + len(items), total)
        st.markdown(
            f"<div style='text-align:center;font-size:0.82rem;color:#64748B;padding-top:0.4rem;'>"
            f"Records {start_num}–{end_num} of {total}</div>",
            unsafe_allow_html=True,
        )
    with p3:
        if st.button("Next →", disabled=(offset + PAGE_SIZE >= total), key="obl_next_btn"):
            st.session_state["obl_page_offset"] = offset + PAGE_SIZE
            st.rerun()

    st.markdown('<div class="ri-section-heading">Inspect & Review Obligation</div>', unsafe_allow_html=True)
    for o in items:
        oid = o["obligation_id"]
        c_left, c_right = st.columns([4.5, 1.3])
        with c_left:
            dl_info = (
                f" · {badge_html(o.get('deadline_type'))} <code>{html.escape(str(o.get('deadline_text')))}</code>"
                if o.get("deadline_text")
                else ""
            )
            st.markdown(
                f"<code>{html.escape(oid)}</code> {badge_html(o.get('obligation_type'))} "
                f"{badge_html(o.get('review_status'))} {badge_html(o.get('confidence_level'))}{dl_info}<br>"
                f"<span style='font-size:0.82rem;color:#334155;'>"
                f"<strong>{html.escape(o['section_ref'])}:</strong> {html.escape(o['wording'])}"
                f"</span>",
                unsafe_allow_html=True,
            )
        with c_right:
            if st.button("Open Detail", key=f"obl_detail_{oid}", use_container_width=True):
                navigate_to(
                    st.session_state,
                    "Obligation Detail",
                    document_id=o["document_id"],
                    section_ref=o["section_ref"],
                    obligation_id=oid,
                )
                st.rerun()
        st.markdown("<hr style='margin:0.45rem 0;border-color:#E2E8F0;'/>", unsafe_allow_html=True)
