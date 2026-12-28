"""View 5 — Security & Audit Ledger (unified Security & Access + Audit Transcript)."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.components.tables import format_timestamp
from app.ui.pages.security_center import render_security_panel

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
    "OBLIGATION_REVIEW_REJECTED",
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


def render_audit_transcript(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    f1, f2 = st.columns([2.2, 1.0])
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
    total = int(resp.get("total", 0))

    if offset >= total and total > 0:
        st.session_state["audit_page_offset"] = 0
        st.rerun()

    st.markdown(
        f'<div class="ci-mono-xs" style="color:#526071;margin:0.25rem 0 0.65rem 0;">'
        f'SHOWING <strong>{len(items)}</strong> OF <strong>{total}</strong> AUTHORIZED EVENT(S) · '
        f'SENSITIVE SOURCE TEXT, SNIPPETS, NOTES &amp; PROMPT PAYLOADS STRIPPED BEFORE LOGGING · '
        f'<em>NOTE: user_id &amp; date-range filters are not exposed by /api/v1/audit-logs</em>'
        f'</div>',
        unsafe_allow_html=True,
    )

    if not items:
        st.info("No audit events match the selected filters.")
        return

    rows_html = []
    for evt in items:
        rows_html.append(
            f'<tr>'
            f'<td class="ci-mono-xs" style="color:#526071;white-space:nowrap;">{html.escape(format_timestamp(evt.get("created_at")))}</td>'
            f'<td class="ci-mono-xs" style="font-weight:600;white-space:nowrap;">{html.escape(str(evt.get("event_id", "")))}</td>'
            f'<td class="ci-mono-xs" style="white-space:nowrap;">{html.escape(str(evt.get("user_id") or "—"))}</td>'
            f'<td style="font-size:0.75rem;white-space:nowrap;">{html.escape(format_label(evt.get("role")))}</td>'
            f'<td class="ci-mono-xs" style="color:#0F172A;">{html.escape(str(evt.get("action", "")))}</td>'
            f'<td class="ci-mono-xs" style="color:#526071;">{html.escape(str(evt.get("resource", "")))}</td>'
            f'<td>{badge_html(evt.get("status"))}</td>'
            f'</tr>'
        )

    st.markdown(
        f'<div class="ci-surface" style="padding:0.45rem 0.75rem;overflow-x:auto;">'
        f'<table style="width:100%;border-collapse:collapse;font-size:0.76rem;">'
        f'<thead>'
        f'<tr style="border-bottom:1.5px solid #0F172A;text-align:left;font-family:var(--ci-font-mono);font-size:0.63rem;letter-spacing:0.06em;text-transform:uppercase;color:#526071;">'
        f'<th style="padding:0.42rem 0.4rem;">Timestamp</th>'
        f'<th style="padding:0.42rem 0.4rem;">Event ID</th>'
        f'<th style="padding:0.42rem 0.4rem;">Identity</th>'
        f'<th style="padding:0.42rem 0.4rem;">Role</th>'
        f'<th style="padding:0.42rem 0.4rem;">Action</th>'
        f'<th style="padding:0.42rem 0.4rem;">Resource</th>'
        f'<th style="padding:0.42rem 0.4rem;">Outcome</th>'
        f'</tr>'
        f'</thead>'
        f'<tbody>{"".join(rows_html)}</tbody>'
        f'</table>'
        f'<style>div.ci-surface table tbody td {{ padding: 0.42rem 0.4rem; border-bottom: 1px solid #DCE0E6; vertical-align: middle; }}</style>'
        f'</div>',
        unsafe_allow_html=True,
    )

    p1, p2, p3 = st.columns([1, 2, 1])
    with p1:
        if st.button("← Previous", disabled=(offset == 0), key="audit_prev_btn"):
            st.session_state["audit_page_offset"] = max(0, offset - PAGE_SIZE)
            st.rerun()
    with p2:
        st.markdown(
            f'<div class="ci-mono-xs" style="text-align:center;color:#526071;padding-top:0.45rem;">'
            f'EVENTS {offset + 1}–{min(offset + len(items), total)} OF {total}'
            f'</div>',
            unsafe_allow_html=True,
        )
    with p3:
        if st.button("Next →", disabled=(offset + PAGE_SIZE >= total), key="audit_next_btn"):
            st.session_state["audit_page_offset"] = offset + PAGE_SIZE
            st.rerun()


def render_audit_ledger(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
    demo_users: list[dict[str, Any]],
    health: dict[str, Any] | None,
) -> None:
    render_page_header(
        "Security & Audit Ledger",
        "Live authorization pipeline, demo role matrix, and sanitized append-only audit transcript.",
        identity,
        kicker="VIEW 05 · SECURITY & AUDIT",
        show_demo_notice=True,
    )

    subview = st.session_state.get("audit_subview", "security")
    with st.container(key="audit_tabs"):
        c1, c2, _sp = st.columns([1.4, 1.4, 4.2])
        with c1:
            if st.button(
                "SECURITY & ACCESS",
                type="primary" if subview == "security" else "secondary",
                key="audit_tab_security",
                use_container_width=True,
            ):
                st.session_state["audit_subview"] = "security"
                st.rerun()
        with c2:
            if st.button(
                "AUDIT TRANSCRIPT",
                type="primary" if subview == "transcript" else "secondary",
                key="audit_tab_transcript",
                use_container_width=True,
            ):
                st.session_state["audit_subview"] = "transcript"
                st.rerun()

    st.markdown("<hr style='margin-top:0 !important;'/>", unsafe_allow_html=True)

    if subview == "transcript":
        render_audit_transcript(client, identity)
    else:
        render_security_panel(client, identity, demo_users, health)


def render_audit_trail(client: RegIntelAPIClient, identity: dict[str, Any]) -> None:
    """Backward-compatible wrapper."""
    render_audit_transcript(client, identity)
