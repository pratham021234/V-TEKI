"""Authorized Document Library page."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.components.tables import documents_to_dataframe
from app.ui.state import navigate_to


def render_documents(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    render_page_header(
        "Document Library",
        "Authorized regulatory and internal policy sources retrieved via backend SQL filtering.",
        identity,
    )

    allowed_levels: list[str] = list(identity.get("allowed_access_levels", []))

    with st.container():
        f1, f2, f3 = st.columns([2.2, 1.2, 1.2])
        with f1:
            search_text = st.text_input(
                "Filter by ID, title, or issuing authority",
                value=st.session_state.get("doc_search_query", ""),
                placeholder="e.g. Reporting, DOC-001, Access...",
                key="doc_search_input",
            )
            st.session_state["doc_search_query"] = search_text
        with f2:
            doc_type_choice = st.selectbox(
                "Document Type",
                options=["All", "regulation", "internal_policy"],
                format_func=lambda v: "All Types" if v == "All" else format_label(v),
                key="doc_type_filter",
            )
        with f3:
            level_options = ["All"] + allowed_levels
            level_choice = st.selectbox(
                "Access Level",
                options=level_options,
                format_func=lambda v: "All Authorized" if v == "All" else v.upper(),
                key="doc_level_filter",
            )

    try:
        resp = client.list_documents(
            document_type=None if doc_type_choice == "All" else doc_type_choice,
            access_level=None if level_choice == "All" else level_choice,
            limit=50,
            offset=0,
        )
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    items: list[dict[str, Any]] = resp.get("items", [])
    if search_text.strip():
        needle = search_text.strip().lower()
        items = [
            d
            for d in items
            if needle in str(d.get("document_id", "")).lower()
            or needle in str(d.get("title", "")).lower()
            or needle in str(d.get("issuing_authority", "")).lower()
        ]

    st.caption(
        f"Showing **{len(items)}** authorized document(s) · "
        f"Scope: {', '.join(lvl.upper() for lvl in resp.get('allowed_access_levels', []))}"
    )

    if not items:
        st.info("No authorized documents match the current filters.")
        return

    st.dataframe(documents_to_dataframe(items), use_container_width=True, hide_index=True)

    st.markdown('<div class="ri-section-heading">Open Source Document</div>', unsafe_allow_html=True)
    for doc in items:
        doc_id = doc["document_id"]
        row_l, row_r = st.columns([4.5, 1.2])
        with row_l:
            adv_badge = (
                ' <span class="ri-badge ri-badge-clarify">Adversarial Fixture</span>'
                if doc.get("is_adversarial")
                else ""
            )
            st.markdown(
                f"<strong>{html.escape(doc_id)}</strong> — {html.escape(doc['title'])} "
                f"{badge_html(doc.get('access_level'))}{adv_badge}<br>"
                f"<span style='font-size:0.78rem;color:#64748B;'>"
                f"{html.escape(doc['issuing_authority'])} · Version {html.escape(doc['version'])} · "
                f"Effective {html.escape(doc['effective_date'])}"
                f"</span>",
                unsafe_allow_html=True,
            )
        with row_r:
            if st.button("Open Reader", key=f"open_doc_{doc_id}", use_container_width=True):
                navigate_to(
                    st.session_state,
                    "Document Reader",
                    document_id=doc_id,
                    section_ref=None,
                )
                st.rerun()
        st.markdown("<hr style='margin:0.45rem 0;border-color:#E2E8F0;'/>", unsafe_allow_html=True)
