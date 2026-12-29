"""Execution Monitor page for approved, failed, and completed simulated executions."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiClientError, WorkFlowGuardAPIClient
from app.ui.components import (
    render_api_error,
    render_empty_state,
    render_page_header,
    render_section_label,
    render_simulation_disclaimer,
    render_status_badge,
)
from app.ui.formatting import (
    format_category,
    format_duration_ms,
    format_status_label,
    format_timestamp,
)
from app.ui.state import (
    KEY_CONFIRM_ACTION,
    KEY_SELECTED_EXECUTION_ID,
    invalidate_scoped_cache,
    navigate_to,
)


def _render_execution_detail_card(
    client: WorkFlowGuardAPIClient,
    employee: dict[str, Any],
    ex: dict[str, Any],
    *,
    assigned_approver_id: str | None = None,
) -> None:
    rid = ex.get("request_id")
    ex_id = ex.get("execution_id")
    ex_status = ex.get("execution_status")
    attempt_num = int(ex.get("attempt_number", 0))
    max_attempts = int(ex.get("max_attempts", 3))

    with st.container(border=True):
        c1, c2 = st.columns([4.5, 1.5])
        with c1:
            st.markdown(
                f"**Execution `{ex_id}`** &nbsp; {render_status_badge(ex_status)} &nbsp; "
                f"· Request **`{rid}`** &nbsp;·&nbsp; Adapter: `{ex.get('integration_name')}`",
                unsafe_allow_html=True,
            )
            st.caption(
                f"Category: {format_category(ex.get('category'))} · "
                f"Attempts: {attempt_num}/{max_attempts} · "
                f"Simulated Ref: {ex.get('external_reference') or '—'} · "
                f"Recovery Required: {'Yes' if ex.get('recovery_required') else 'No'}"
            )
        with c2:
            if st.button("View Timeline", key=f"wfg_exec_tl_{ex_id}", width="stretch"):
                navigate_to(st.session_state, "Audit Explorer", execution_id=ex_id)
                st.rerun()

        if ex.get("error_code"):
            st.warning(f"Latest failure: **`{ex.get('error_code')}`** — {ex.get('error_message') or ''}")

        attempts = ex.get("attempts") or []
        if attempts:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Attempt": a.get("attempt_number"),
                            "Status": format_status_label(a.get("status")),
                            "Adapter": a.get("integration_name"),
                            "Duration": format_duration_ms(a.get("duration_ms")),
                            "Simulated Ref": a.get("external_reference") or "—",
                            "Failure Code": a.get("error_code") or "—",
                            "Completed (UTC)": format_timestamp(a.get("completed_at")),
                        }
                        for a in attempts
                    ]
                ),
                width="stretch",
                hide_index=True,
            )

        # Retry control ONLY when FAILED, within max attempts, and caller is exact assigned approver.
        can_retry = (
            ex_status == "FAILED"
            and attempt_num < max_attempts
            and assigned_approver_id == employee["employee_id"]
        )
        if can_retry:
            reason_key = f"wfg_retry_reason_{rid}"
            st.text_input("Retry reason (optional)", key=reason_key, max_chars=500, placeholder="Document why retry is safe...")
            pending = st.session_state.get(KEY_CONFIRM_ACTION)
            if st.button("Retry Execution", key=f"wfg_btn_retry_{rid}", type="primary"):
                st.session_state[KEY_CONFIRM_ACTION] = {"type": "retry", "request_id": rid}
                st.rerun()
            if isinstance(pending, dict) and pending.get("type") == "retry" and pending.get("request_id") == rid:
                st.warning(f"Confirm simulated retry for **`{rid}`** (attempt {attempt_num + 1}/{max_attempts})?")
                cy, cn, _ = st.columns([1.4, 1.2, 4])
                with cy:
                    if st.button("Confirm Retry", key=f"wfg_conf_retry_{rid}", type="primary", width="stretch"):
                        try:
                            res = client.retry_execution(rid, reason=st.session_state.get(reason_key) or None)
                            st.session_state[KEY_CONFIRM_ACTION] = None
                            invalidate_scoped_cache(st.session_state)
                            st.success(f"Retry completed: {res.get('execution_status')} (ref: {res.get('external_reference') or '—'}).")
                            st.rerun()
                        except ApiClientError as err:
                            st.session_state[KEY_CONFIRM_ACTION] = None
                            render_api_error(err, context="Retry Execution")
                with cn:
                    if st.button("Cancel", key=f"wfg_canc_retry_{rid}", width="stretch"):
                        st.session_state[KEY_CONFIRM_ACTION] = None
                        st.rerun()


def render(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    render_page_header(
        "Execution Monitor",
        "Inspect simulated enterprise executions, trigger eligible approved executions, and retry failed ones.",
    )
    render_simulation_disclaimer()

    # Direct lookup (no global /api/executions list endpoint exists in Stages 1–8).
    render_section_label("Direct Lookup")
    lk1, lk2, lk3 = st.columns([2.2, 2.2, 1.2])
    with lk1:
        lookup_exec_id = st.text_input("Execution ID (UUID)", value=st.session_state.get(KEY_SELECTED_EXECUTION_ID) or "", key="wfg_lk_exec")
    with lk2:
        lookup_req_id = st.text_input("Request ID", placeholder="e.g. REQ-2026-00001", key="wfg_lk_req")
    with lk3:
        st.markdown("<div style='height:1.65rem;'></div>", unsafe_allow_html=True)
        if st.button("Refresh", key="wfg_exec_refresh", width="stretch"):
            invalidate_scoped_cache(st.session_state)
            st.rerun()

    if lookup_exec_id.strip():
        try:
            ex = client.get_execution_by_id(lookup_exec_id.strip())
            assigned_id = None
            try:
                det = client.get_request_detail(ex["request_id"])
                assigned_id = (det.get("approval") or {}).get("approver_id")
            except ApiClientError:
                pass
            _render_execution_detail_card(client, employee, ex, assigned_approver_id=assigned_id)
        except ApiClientError as err:
            render_api_error(err, context="Execution Lookup")

    if lookup_req_id.strip():
        try:
            ex = client.get_request_execution(lookup_req_id.strip())
            det = client.get_request_detail(lookup_req_id.strip())
            _render_execution_detail_card(client, employee, ex, assigned_approver_id=(det.get("approval") or {}).get("approver_id"))
        except ApiClientError as err:
            render_api_error(err, context="Request Execution Lookup")

    # Approved requests awaiting execution
    render_section_label("Approved Requests Awaiting Execution")
    try:
        approved_list = client.list_requests(status="APPROVED", page=1, page_size=50).get("items") or []
    except ApiClientError as err:
        render_api_error(err, context="Approved Requests")
        approved_list = []

    if not approved_list:
        render_empty_state("No Approved Requests Pending Execution", "All approved requests have been processed or none are currently in APPROVED state.")
    else:
        pending_confirm = st.session_state.get(KEY_CONFIRM_ACTION)
        for item in approved_list:
            rid = item.get("request_id")
            assigned_id = None
            try:
                det = client.get_request_detail(rid)
                assigned_id = (det.get("approval") or {}).get("approver_id")
            except ApiClientError:
                pass
            is_assignee = assigned_id == employee["employee_id"]

            with st.container(border=True):
                c1, c2 = st.columns([4, 2])
                with c1:
                    st.markdown(
                        f"**`{rid}`** &nbsp; {render_status_badge('APPROVED')} &nbsp; "
                        f"· {format_category(item.get('category'))} · Requester: `{item.get('employee_id')}`",
                        unsafe_allow_html=True,
                    )
                    st.caption(f"Assigned approver: {assigned_id or '—'} · {item.get('original_text_preview')}")
                with c2:
                    if is_assignee:
                        if st.button("Execute (Simulated)", key=f"wfg_btn_exec_{rid}", type="primary", width="stretch"):
                            st.session_state[KEY_CONFIRM_ACTION] = {"type": "execute", "request_id": rid}
                            st.rerun()
                    else:
                        st.caption("Only assigned approver may execute.")

                if isinstance(pending_confirm, dict) and pending_confirm.get("type") == "execute" and pending_confirm.get("request_id") == rid:
                    st.info(f"Confirm **simulated** execution of **`{rid}`** via its registered mock adapter?")
                    note_key = f"wfg_exec_note_{rid}"
                    st.text_input("Operational note (optional)", key=note_key, max_chars=500)
                    cy, cn, _ = st.columns([1.4, 1.2, 4])
                    with cy:
                        if st.button("Confirm Execute", key=f"wfg_conf_exec_{rid}", type="primary", width="stretch"):
                            try:
                                res = client.execute_request(rid, note=st.session_state.get(note_key) or None)
                                st.session_state[KEY_CONFIRM_ACTION] = None
                                invalidate_scoped_cache(st.session_state)
                                st.success(f"Executed `{rid}` → {res.get('request_status')} (simulated ref: {res.get('external_reference') or '—'}).")
                                st.rerun()
                            except ApiClientError as err:
                                st.session_state[KEY_CONFIRM_ACTION] = None
                                render_api_error(err, context="Execute Request")
                    with cn:
                        if st.button("Cancel", key=f"wfg_canc_exec_{rid}", width="stretch"):
                            st.session_state[KEY_CONFIRM_ACTION] = None
                            st.rerun()

    # Recent FAILED / EXECUTING / COMPLETED executions accessible to the current employee
    render_section_label("Accessible Executions (Failed, Executing & Completed)")
    st.caption("Note: Stages 1–8 have no global `/api/executions` list endpoint, so rows below are discovered via `GET /api/requests` and filtered by backend authorization.")
    found_any = False
    for st_name in ("FAILED", "EXECUTING", "COMPLETED"):
        try:
            reqs = client.list_requests(status=st_name, page=1, page_size=25).get("items") or []
        except ApiClientError:
            continue
        for item in reqs:
            rid = item["request_id"]
            try:
                ex = client.get_request_execution(rid)
                det = client.get_request_detail(rid)
                found_any = True
                _render_execution_detail_card(
                    client,
                    employee,
                    ex,
                    assigned_approver_id=(det.get("approval") or {}).get("approver_id"),
                )
            except ApiClientError as err:
                if err.status_code in (403, 404):
                    continue
                render_api_error(err, context=f"Execution for {rid}")
    if not found_any:
        render_empty_state("No Accessible Executions", "No executed requests are visible for the currently selected employee.")
