"""Audit Explorer page for paginated event search and lifecycle timelines."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiClientError, WorkFlowGuardAPIClient
from app.ui.components import (
    render_api_error,
    render_empty_state,
    render_page_header,
    render_section_label,
)
from app.ui.formatting import (
    format_category,
    format_status_label,
    format_timestamp,
)
from app.ui.state import (
    KEY_SELECTED_EXECUTION_ID,
    KEY_SELECTED_REQUEST_ID,
    invalidate_scoped_cache,
)


def _render_audit_search(client: WorkFlowGuardAPIClient) -> None:
    f1, f2, f3, f4 = st.columns([1.4, 1.4, 1.2, 1.1])
    with f1:
        req_id = st.text_input("Request ID", placeholder="REQ-2026-00001", key="wfg_aud_req")
    with f2:
        action = st.text_input("Action", placeholder="e.g. REQUEST_APPROVED", key="wfg_aud_action")
    with f3:
        actor = st.text_input("Actor ID", placeholder="e.g. EMP-005", key="wfg_aud_actor")
    with f4:
        category = st.selectbox("Category", ["All", "invoice", "system_access", "leave", "equipment", "unknown"], key="wfg_aud_cat")

    g1, g2, g3, g4, g5 = st.columns([1.1, 1.0, 0.9, 1.0, 1.0])
    with g1:
        outcome = st.selectbox("Outcome", ["All", "success", "failure", "info"], key="wfg_aud_outcome")
    with g2:
        period = st.selectbox("Period (UTC)", ["all", "24h", "7d", "30d", "90d"], key="wfg_aud_period")
    with g3:
        sort_order = st.selectbox("Sort", ["desc", "asc"], key="wfg_aud_sort")
    with g4:
        page_size = st.selectbox("Per page", [10, 20, 50, 100], index=1, key="wfg_aud_ps")
    with g5:
        page = st.number_input("Page", min_value=1, value=1, step=1, key="wfg_aud_page")

    try:
        res = client.search_audit_events(
            request_id=req_id or None,
            action=action or None,
            actor_id=actor or None,
            category=None if category == "All" else category,
            outcome=None if outcome == "All" else outcome,
            period=period,
            sort=sort_order,
            page=int(page),
            page_size=int(page_size),
        )
    except ApiClientError as err:
        render_api_error(err, context="Audit Event Search")
        if err.status_code == 403:
            st.info(
                "Global audit event search is restricted to **Manager**, **Finance Approver**, "
                "and **IT Admin** roles. Use the **Lifecycle Timelines** tab to inspect "
                "timelines for your own requests or executions."
            )
        return

    items = res.get("items") or []
    total = int(res.get("total", 0))
    total_pages = int(res.get("total_pages", 0))
    st.caption(
        f"Showing {len(items)} of {total} immutable audit events "
        f"(page {res.get('page', 1)} of {max(total_pages, 1)}). "
        "Sensitive fields (comments, original text, secrets, content hashes) are redacted by the backend."
    )

    if not items:
        render_empty_state("No Matching Audit Events", "No persisted audit events match the active filters.")
        return

    df = pd.DataFrame(
        [
            {
                "Timestamp (UTC)": format_timestamp(e.get("timestamp")),
                "Action": e.get("action"),
                "Outcome": format_status_label(e.get("outcome")),
                "Actor": e.get("actor_id"),
                "Request ID": e.get("request_id") or "—",
                "Category": format_category(e.get("category")) if e.get("category") else "—",
                "Transition": f"{e.get('previous_status') or '—'} → {e.get('new_status') or '—'}",
                "Sanitized Metadata": json.dumps(e.get("safe_details") or {}, ensure_ascii=False),
            }
            for e in items
        ]
    )
    st.dataframe(df, width="stretch", hide_index=True)


def _render_timelines(client: WorkFlowGuardAPIClient) -> None:
    col_req, col_ex = st.columns(2)

    with col_req:
        render_section_label("Request Lifecycle Timeline")
        req_id = st.text_input(
            "Request ID",
            value=st.session_state.get(KEY_SELECTED_REQUEST_ID) or "",
            placeholder="e.g. REQ-2026-00001",
            key="wfg_tl_req_input",
        )
        if req_id.strip():
            try:
                tl = client.get_request_timeline(req_id.strip())
                st.caption(f"Request `{tl.get('request_id')}` · Status: **{tl.get('current_status')}** · Category: {format_category(tl.get('category'))}")
                entries = tl.get("entries") or []
                if not entries:
                    render_empty_state("Empty Timeline", "No audit events recorded for this request.")
                else:
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Timestamp (UTC)": format_timestamp(e.get("timestamp")),
                                    "Action": e.get("action"),
                                    "Actor": e.get("actor_id") or "—",
                                    "Outcome": format_status_label(e.get("outcome")),
                                    "Summary": e.get("summary"),
                                }
                                for e in entries
                            ]
                        ),
                        width="stretch",
                        hide_index=True,
                    )
                if tl.get("missing_event_note"):
                    st.caption(tl["missing_event_note"])
            except ApiClientError as err:
                render_api_error(err, context="Request Timeline")

    with col_ex:
        render_section_label("Execution Attempt Timeline (Simulated)")
        ex_id = st.text_input(
            "Execution ID (UUID)",
            value=st.session_state.get(KEY_SELECTED_EXECUTION_ID) or "",
            placeholder="Paste execution UUID",
            key="wfg_tl_exec_input",
        )
        if ex_id.strip():
            try:
                tl = client.get_execution_timeline(ex_id.strip())
                st.caption(
                    f"Execution `{tl.get('execution_id')}` · Request `{tl.get('request_id')}` · "
                    f"Status: **{tl.get('execution_status')}** · Attempt #{tl.get('attempt_number')} · Simulated: Yes"
                )
                entries = tl.get("entries") or []
                if not entries:
                    render_empty_state("Empty Execution Timeline", "No execution events found.")
                else:
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Timestamp (UTC)": format_timestamp(e.get("timestamp")),
                                    "Type": e.get("entry_type"),
                                    "Action": e.get("action"),
                                    "Outcome": format_status_label(e.get("outcome")),
                                    "Summary": e.get("summary"),
                                }
                                for e in entries
                            ]
                        ),
                        width="stretch",
                        hide_index=True,
                    )
            except ApiClientError as err:
                render_api_error(err, context="Execution Timeline")


def render(client: WorkFlowGuardAPIClient, _employee: dict[str, Any]) -> None:
    render_page_header(
        "Audit Explorer",
        "Search immutable append-only audit logs and inspect redacted request or simulated execution timelines.",
    )
    if st.button("Refresh Audit Data", key="wfg_aud_refresh"):
        invalidate_scoped_cache(st.session_state)
        st.rerun()

    tab_search, tab_timelines = st.tabs(["Audit Event Search", "Lifecycle Timelines"])
    with tab_search:
        _render_audit_search(client)
    with tab_timelines:
        _render_timelines(client)
