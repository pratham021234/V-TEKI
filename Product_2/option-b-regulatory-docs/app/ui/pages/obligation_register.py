"""View 3 — Obligation Register & Review Ledger (Chancery & Ink editorial precision)."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.state import navigate_to

PAGE_SIZE = 10

_REGISTER_TABS: tuple[tuple[str, str], ...] = (
    ("all", "ALL MANDATORY"),
    ("requirements", "REQUIREMENTS"),
    ("prohibitions", "PROHIBITIONS"),
    ("needs_review", "NEEDS REVIEW"),
)


def render_obligation_register(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    render_page_header(
        "Obligation Register",
        "Mandatory requirements and prohibitions ledger with exact source links and human review status.",
        identity,
        kicker="VIEW 03 · OBLIGATION REGISTER & REVIEW DESK",
    )

    try:
        docs_resp = client.list_documents(limit=50, offset=0)
        doc_ids = [d["document_id"] for d in docs_resp.get("items", [])]
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    # Editorial underline tabs
    active_tab = st.session_state.get("register_tab", "all")
    with st.container(key="register_tabs"):
        tcols = st.columns([1.2, 1.1, 1.1, 1.1, 3.0])
        for col, (tkey, tlabel) in zip(tcols[:4], _REGISTER_TABS):
            with col:
                if st.button(
                    tlabel,
                    type="primary" if active_tab == tkey else "secondary",
                    key=f"reg_tab_{tkey}",
                    use_container_width=True,
                ):
                    st.session_state["register_tab"] = tkey
                    st.session_state["obl_page_offset"] = 0
                    st.rerun()

    st.markdown("<hr style='margin-top:0 !important;'/>", unsafe_allow_html=True)

    # Compact secondary filters (preserves all existing backend query params)
    f1, f2, f3, f4, f5 = st.columns([1.1, 1.3, 1.1, 1.1, 0.9])
    with f1:
        doc_filter = st.selectbox(
            "Document",
            options=["All"] + doc_ids,
            key="obl_filter_doc",
        )
    with f2:
        dl_filter = st.selectbox(
            "Deadline Category",
            options=["All", "response_deadline", "minimum_retention", "periodic_interval", "absolute_date"],
            format_func=lambda v: "All Categories" if v == "All" else format_label(v),
            key="obl_filter_dl",
        )
    with f3:
        status_filter = st.selectbox(
            "Review Status",
            options=["All", "pending", "approved", "rejected", "needs_clarification"],
            format_func=lambda v: "All Statuses" if v == "All" else format_label(v),
            key="obl_filter_status",
        )
    with f4:
        conf_filter = st.selectbox(
            "Confidence",
            options=["All", "high", "medium", "low"],
            format_func=lambda v: "All Levels" if v == "All" else format_label(v),
            key="obl_filter_conf",
        )
    with f5:
        sort_order = st.selectbox(
            "Order",
            options=["asc", "desc"],
            format_func=lambda v: "Asc" if v == "asc" else "Desc",
            key="obl_sort_order",
        )

    # Map editorial tab -> existing backend parameters
    obl_type_param: str | None = None
    req_review_param: bool | None = None
    status_param: str | None = None if status_filter == "All" else status_filter
    if active_tab == "requirements":
        obl_type_param = "requirement"
    elif active_tab == "prohibitions":
        obl_type_param = "prohibition"
    elif active_tab == "needs_review":
        if status_param is None:
            status_param = "pending"

    offset = int(st.session_state.get("obl_page_offset", 0))
    try:
        resp = client.list_obligations(
            document_id=None if doc_filter == "All" else doc_filter,
            obligation_type=obl_type_param,
            deadline_type=None if dl_filter == "All" else dl_filter,
            review_status=status_param,
            confidence_level=None if conf_filter == "All" else conf_filter,
            review_required=req_review_param,
            sort_by="obligation_id",
            sort_order=sort_order,
            limit=PAGE_SIZE,
            offset=offset,
        )
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    items: list[dict[str, Any]] = resp.get("items", [])
    total: int = int(resp.get("total", 0))
    counts = resp.get("summary_counts", {})

    if offset >= total and total > 0:
        st.session_state["obl_page_offset"] = 0
        st.rerun()

    st.markdown(
        f'<div class="ci-mono-xs" style="color:#526071;margin:0.3rem 0 0.65rem 0;">'
        f'SHOWING <strong>{len(items)}</strong> OF <strong>{total}</strong> AUTHORIZED MANDATORY OBLIGATION(S) '
        f'· REQUIREMENTS: {counts.get("by_type", {}).get("requirement", 0)} '
        f'· PROHIBITIONS: {counts.get("by_type", {}).get("prohibition", 0)} '
        f'· WITH TIMING: {counts.get("with_deadline_count", 0)}'
        f'</div>',
        unsafe_allow_html=True,
    )

    if not items:
        st.info("No obligations match the selected filters within your authorized scope.")
        return

    # Header rule for ledger rows
    st.markdown(
        '<div style="border-top:1.5px solid #0F172A;border-bottom:1px solid #DCE0E6;padding:0.38rem 0.25rem;'
        'font-family:var(--ci-font-mono);font-size:0.64rem;font-weight:600;letter-spacing:0.06em;'
        'text-transform:uppercase;color:#526071;display:grid;grid-template-columns:2.4fr 3.6fr 1.6fr 1.2fr 1.3fr;gap:0.6rem;">'
        '<div>Obligation / Ref</div><div>Normalized Summary</div><div>Deadline</div><div>Confidence</div><div>Status / Actions</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    is_viewer = identity.get("role") == "viewer"

    for o in items:
        oid = str(o["obligation_id"])
        sref = str(o["section_ref"])
        did = str(o["document_id"])
        dl_html = (
            f'{badge_html(o.get("deadline_type"))}<br>'
            f'<span style="font-size:0.75rem;color:#0F172A;">{html.escape(str(o["deadline_text"]))}</span>'
            if o.get("deadline_text")
            else '<span class="ci-mono-xs" style="color:#8A96A6;">—</span>'
        )
        conf_val = float(o.get("confidence", 0.0))
        conf_lvl = str(o.get("confidence_level", ""))

        r_id, r_sum, r_dl, r_conf, r_act = st.columns([2.15, 3.35, 1.55, 1.0, 1.75])
        with r_id:
            st.markdown(
                f'<div class="ci-mono-xs" style="font-weight:700;color:#0F172A;">{html.escape(oid)}</div>'
                f'<div class="ci-mono-xs" style="color:#1D4ED8;margin:0.15rem 0;">{html.escape(sref)}</div>'
                f'<div>{badge_html(o.get("obligation_type"))}</div>',
                unsafe_allow_html=True,
            )
        with r_sum:
            st.markdown(
                f'<div style="font-size:0.81rem;color:#0F172A;line-height:1.4;">'
                f'{html.escape(str(o.get("normalized_summary", "")))}'
                f'</div>'
                f'<div class="ci-mono-xs" style="color:#64748B;margin-top:0.18rem;">'
                f'[{o["start_offset"]}:{o["end_offset"]}]'
                f'</div>',
                unsafe_allow_html=True,
            )
        with r_dl:
            st.markdown(dl_html, unsafe_allow_html=True)
        with r_conf:
            st.markdown(
                f'{badge_html(conf_lvl, label=f"{conf_val:.2f}")}<br>'
                f'<span class="ci-mono-xs" style="color:#526071;">{html.escape(conf_lvl.upper())}</span>',
                unsafe_allow_html=True,
            )
        with r_act:
            st.markdown(badge_html(o.get("review_status")), unsafe_allow_html=True)
            b1, b2 = st.columns(2)
            with b1:
                if st.button(
                    "SOURCE",
                    key=f"reg_src_{oid}",
                    use_container_width=True,
                    help=f"Open {sref} in Codex with exact highlight",
                ):
                    navigate_to(
                        st.session_state,
                        "Codex",
                        document_id=did,
                        section_ref=sref,
                        highlight_obligation_id=oid,
                    )
                    st.rerun()
            with b2:
                if st.button(
                    "INSPECT" if is_viewer else "REVIEW",
                    key=f"reg_rev_{oid}",
                    type="secondary",
                    use_container_width=True,
                ):
                    navigate_to(
                        st.session_state,
                        "Obligation Detail",
                        document_id=did,
                        section_ref=sref,
                        obligation_id=oid,
                        highlight_obligation_id=oid,
                    )
                    st.rerun()

        st.markdown("<hr style='margin:0.35rem 0 !important;border-color:#DCE0E6 !important;'/>", unsafe_allow_html=True)

    # Pagination
    p1, p2, p3 = st.columns([1, 2, 1])
    with p1:
        if st.button("← Previous", disabled=(offset == 0), key="obl_prev_btn"):
            st.session_state["obl_page_offset"] = max(0, offset - PAGE_SIZE)
            st.rerun()
    with p2:
        st.markdown(
            f'<div class="ci-mono-xs" style="text-align:center;color:#526071;padding-top:0.45rem;">'
            f'RECORDS {offset + 1}–{min(offset + len(items), total)} OF {total}'
            f'</div>',
            unsafe_allow_html=True,
        )
    with p3:
        if st.button("Next →", disabled=(offset + PAGE_SIZE >= total), key="obl_next_btn"):
            st.session_state["obl_page_offset"] = offset + PAGE_SIZE
            st.rerun()
