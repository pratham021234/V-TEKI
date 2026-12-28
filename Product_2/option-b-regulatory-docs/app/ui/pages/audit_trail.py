"""Append-only sanitized Audit Trail browser backed by `/api/v1/audit-logs`."""

from __future__ import annotations

from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import format_label
from app.ui.components.tables import audit_logs_to_dataframe

KNOWN_ACTIONS: tuple[str, ...] = (
    "All",
    "DOCUMENT_LIST_ACCESSED",
    "DOCUMENT_ACCESSED",
    "DOCUMENT_ACCESS_DENIED",
    "SECTION_ACCESSED",
    "SECTION_ACCESS_DENIED",
    "OBLIGATION_LIST_ACCESSED",
    "OBLIGATION_ACCESSED",
    "OBLIGATION_ACCESS_DENIED",
    "OBLIGATION_CREATED",
    "OBLIGATIONS_SYNCHRONIZED",
    "OBLIGATION_APPROVED",
    "OBLIGATION_REJECTED",
    "OBLIGATION_NEEDS_CLARIFICATION",
    "SEARCH_EXECUTED",
    "QUESTION_ASKED",
    "QUESTION_ANSWERED",
    "QUESTION_INSUFFICIENT_EVIDENCE",
    "PROMPT_INJECTION_DETECTED",
    "CITATION_VALIDATION_FAILED",
    "IDENTITY_RESOLUTION_DENIED",
    "REQUEST_VALIDATION_FAILED",
)

PAGE_SIZE = 25


def render_audit_trail(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    render_page_header(
        "Audit Trail",
        "Sanitized, append-only operational and security events visible to your active role.",
        identity,
    )

    f1, f2 = st.columns([2, 1])
    with f1:
        action_choice = st.selectbox("Action", options=list(KNOWN_ACTIONS), key="audit_action_filter")
    with f2:
        status_choice = st.selectbox(
            "Status",
            options=["All", "success", "denied", "failure"],
            format_func=lambda v: "All Statuses" if v == "All" else format_label(v),
            key="audit_status_filter",
        )

    offset = int(st.session_state.get("audit_page_offset", 0))
    try:
        resp = client.list_audit_logs(
            action=None if action_choice == "All" else action_choice,
            status=None if status_choice == "All" else status_choice,
            limit=PAGE_SIZE,
            offset=offset,
        )
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    items = resp.get("items", [])
    total = resp.get("total", 0)

    if offset >= total and total > 0:
        st.session_state["audit_page_offset"] = 0
        st.rerun()

    st.caption(
        f"Showing **{len(items)}** of **{total}** authorized event(s). "
        "Raw source text, snippets, review notes, and prompt payloads are stripped before logging. "
        "*(Note: user and date-range query filters are not currently exposed by `/api/v1/audit-logs`.)*"
    )

    if not items:
        st.info("No audit events match the selected filters.")
        return

    st.dataframe(audit_logs_to_dataframe(items), use_container_width=True, hide_index=True)

    p1, p2, p3 = st.columns([1, 2, 1])
    with p1:
        if st.button("← Previous", disabled=(offset == 0), key="audit_prev_btn"):
            st.session_state["audit_page_offset"] = max(0, offset - PAGE_SIZE)
            st.rerun()
    with p2:
        st.markdown(
            f"<div style='text-align:center;font-size:0.82rem;color:#64748B;padding-top:0.4rem;'>"
            f"Events {offset + 1}–{min(offset + len(items), total)} of {total}</div>",
            unsafe_allow_html=True,
        )
    with p3:
        if st.button("Next →", disabled=(offset + PAGE_SIZE >= total), key="audit_next_btn"):
            st.session_state["audit_page_offset"] = offset + PAGE_SIZE
            st.rerun()
