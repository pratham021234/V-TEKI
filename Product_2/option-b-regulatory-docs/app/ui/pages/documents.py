"""View 2 — CODEX: Folio Shelf + Split Traceability Reader.

Unifies document browsing and exact-offset source reading into one editorial
workspace without dropping any existing functionality.
"""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.pages.document_reader import render_split_reader


def render_codex(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    render_page_header(
        "Codex",
        "Archival folio shelf and immutable source-offset reader backed strictly by authorized API queries.",
        identity,
        kicker="VIEW 02 · CODEX & TRACEABILITY READER",
    )

    try:
        docs_resp = client.list_documents(limit=50, offset=0)
        obls_resp = client.list_obligations(limit=200, offset=0)
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    docs: list[dict[str, Any]] = docs_resp.get("items", [])
    if not docs:
        st.info("No documents are authorized for your current identity.")
        return

    # Aggregate real mandatory obligation counts per authorized doc
    obl_counts_by_doc: dict[str, int] = {}
    for o in obls_resp.get("items", []):
        did = str(o.get("document_id", ""))
        obl_counts_by_doc[did] = obl_counts_by_doc.get(did, 0) + 1

    # Compact filter bar
    f1, f2, f3 = st.columns([2.2, 1.1, 1.1])
    with f1:
        query = st.text_input(
            "Filter folios",
            value=st.session_state.get("doc_search_query", ""),
            placeholder="Filter by ID, title, or issuing authority...",
            label_visibility="collapsed",
            key="codex_filter_input",
        )
        st.session_state["doc_search_query"] = query
    with f2:
        type_filter = st.selectbox(
            "Type",
            options=["All", "regulation", "internal_policy"],
            format_func=lambda v: "All Types" if v == "All" else format_label(v),
            label_visibility="collapsed",
            key="codex_type_filter",
        )
    with f3:
        allowed_levels = list(identity.get("allowed_access_levels", []))
        lvl_filter = st.selectbox(
            "Access",
            options=["All"] + allowed_levels,
            format_func=lambda v: "All Authorized" if v == "All" else v.upper(),
            label_visibility="collapsed",
            key="codex_level_filter",
        )

    filtered_docs = docs
    if type_filter != "All":
        filtered_docs = [d for d in filtered_docs if d.get("document_type") == type_filter]
    if lvl_filter != "All":
        filtered_docs = [d for d in filtered_docs if d.get("access_level") == lvl_filter]
    if query.strip():
        needle = query.strip().lower()
        filtered_docs = [
            d
            for d in filtered_docs
            if needle in str(d.get("document_id", "")).lower()
            or needle in str(d.get("title", "")).lower()
            or needle in str(d.get("issuing_authority", "")).lower()
        ]

    if not filtered_docs:
        st.info("No authorized folios match the current filter criteria.")
        return

    # Ensure valid active document selection
    filtered_ids = [str(d["document_id"]) for d in filtered_docs]
    selected_doc_id = st.session_state.get("selected_document_id")
    if selected_doc_id not in filtered_ids:
        selected_doc_id = filtered_ids[0]
        st.session_state["selected_document_id"] = selected_doc_id
        st.session_state.pop("selected_section_ref", None)
        st.session_state.pop("highlight_obligation_id", None)

    # ================= FOLIO SHELF =================
    st.markdown(
        f'<div class="ci-section-label">Folio Shelf — {len(filtered_docs)} Authorized Document(s)</div>',
        unsafe_allow_html=True,
    )

    shelf_cols = st.columns(len(filtered_docs))
    for col, doc in zip(shelf_cols, filtered_docs):
        did = str(doc["document_id"])
        lvl = str(doc.get("access_level", "public")).lower()
        is_active = did == selected_doc_id
        active_cls = "ci-folio-card-active" if is_active else ""
        adv_badge = (
            ' <span class="ri-badge ri-badge-adv">Untrusted Fixture</span>'
            if doc.get("is_adversarial")
            else ""
        )
        eff = html.escape(str(doc.get("effective_date", "—")))
        auth = html.escape(str(doc.get("issuing_authority", "")))
        ocount = obl_counts_by_doc.get(did, 0)
        with col:
            st.markdown(
                f'<div class="ci-folio-card ci-folio-card-{html.escape(lvl)} {active_cls}">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.25rem;flex-wrap:wrap;">'
                f'<span class="ci-mono-xs" style="font-weight:700;color:#0F172A;">{html.escape(did)}</span>'
                f'{badge_html(lvl)}'
                f'</div>'
                f'<div class="ci-folio-title">{html.escape(str(doc.get("title", "")))}</div>'
                f'<div class="ci-folio-meta">'
                f'Eff. {eff} · {ocount} obl(s){adv_badge}'
                f'</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
            if st.button(
                "ACTIVE FOLIO" if is_active else "OPEN FOLIO",
                type="primary" if is_active else "secondary",
                key=f"folio_btn_{did}",
                use_container_width=True,
                help=f"{did} — {auth}",
            ):
                st.session_state["selected_document_id"] = did
                st.session_state.pop("selected_section_ref", None)
                st.session_state.pop("highlight_obligation_id", None)
                st.rerun()

    st.markdown("<hr />", unsafe_allow_html=True)

    # ================= SPLIT READER (58% / 42%) =================
    render_split_reader(client, identity, selected_doc_id)


def render_documents(client: RegIntelAPIClient, identity: dict[str, Any]) -> None:
    """Backward-compatible alias."""
    render_codex(client, identity)
