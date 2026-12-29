"""VIEW 05 — Execution Monitor (Interlock Console)."""

from __future__ import annotations

import html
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
    get_status_accent,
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
    rid = str(ex.get("request_id") or "")
    ex_id = str(ex.get("execution_id") or "")
    ex_status = ex.get("execution_status")
    accent = get_status_accent(ex_status)
    attempt_num = int(ex.get("attempt_number", 0))
    max_attempts = int(ex.get("max_attempts", 3))

    with st.container(border=True):
        c1, c2 = st.columns([4.8, 1.4], vertical_alignment="top")
        with c1:
            rec_lbl = "REQUIRED" if ex.get("recovery_required") else "NO"
            st.markdown(
                f'<div class="wfg-exec-panel" style="--wfg-exec-accent:{accent};margin-bottom:0.35rem;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">'
                f'<div>{render_status_badge(ex_status)} &nbsp; '
                f'<span class="wfg-mono" style="font-weight:600;font-size:0.84rem;">{html.escape(rid)}</span> &nbsp;·&nbsp; '
                f'<span class="wfg-mono" style="font-size:0.74rem;color:#6B6A65;">'
                f'{html.escape(str(ex.get("integration_name")))} :: {html.escape(str(ex.get("operation")))}</span></div>'
                f'<span class="wfg-mono" style="font-size:0.68rem;color:#6B6A65;">'
                f'{html.escape(format_category(ex.get("category")))} · ATTEMPT {attempt_num}/{max_attempts} · RECOVERY: {rec_lbl}</span>'
                f"</div>"
                f'<div class="wfg-exec-keys">'
                f'<div><div class="wfg-exec-key-lbl">Execution ID</div><div class="wfg-exec-key-val">{html.escape(ex_id)}</div></div>'
                f'<div><div class="wfg-exec-key-lbl">Execution / Idempotency Key</div><div class="wfg-exec-key-val">{html.escape(str(ex.get("execution_key") or ex.get("idempotency_key") or "—"))}</div></div>'
                f'<div><div class="wfg-exec-key-lbl">Simulated Reference</div><div class="wfg-exec-key-val">{html.escape(str(ex.get("external_reference") or "—"))}</div></div>'
                f"</div></div>",
                unsafe_allow_html=True,
            )
        with c2:
            if st.button("View Timeline", key=f"wfg_exec_tl_{ex_id}", width="stretch"):
                navigate_to(st.session_state, "Audit Explorer", execution_id=ex_id)
                st.rerun()

        if ex.get("error_code"):
            st.markdown(
                f'<div class="wfg-receipt-err" style="--wfg-err-color:#DC2626;">'
                f'<div class="wfg-receipt-head">EXECUTION FAULT · {html.escape(str(ex.get("error_code")))}</div>'
                f'<div class="wfg-receipt-body">{html.escape(str(ex.get("error_message") or ""))}</div></div>',
                unsafe_allow_html=True,
            )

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

        can_retry = (
            ex_status == "FAILED"
            and attempt_num < max_attempts
            and assigned_approver_id == employee["employee_id"]
        )
        if can_retry:
            reason_key = f"wfg_retry_reason_{rid}"
            st.text_input("Retry reason (optional)", key=reason_key, max_chars=500, placeholder="Document why retry is safe...")
            pending = st.session_state.get(KEY_CONFIRM_ACTION)
            if st.button("Retry Execution", key=f"wfg_btn_retry_{rid}"):
                st.session_state[KEY_CONFIRM_ACTION] = {"type": "retry", "request_id": rid}
                st.rerun()
            if isinstance(pending, dict) and pending.get("type") == "retry" and pending.get("request_id") == rid:
                st.warning(f"Confirm simulated retry for **`{rid}`** (attempt {attempt_num + 1}/{max_attempts})?")
                cy, cn, _ = st.columns([1.5, 1.1, 4.2])
                with cy:
                    if st.button("Confirm Retry", key=f"wfg_conf_retry_{rid}", width="stretch"):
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
        "Inspect simulated executions, trigger eligible approved dispatches, and manage bounded retries.",
        eyebrow="INTERLOCK CONSOLE / IDEMPOTENT EXECUTION",
    )
    render_simulation_disclaimer()

    render_section_label("Direct Lookup", tag="UUID OR REQUEST ID")
    with st.container(border=True):
        lk1, lk2, lk3 = st.columns([2.2, 2.2, 1.1], vertical_alignment="bottom")
        with lk1:
            lookup_exec_id = st.text_input("Execution ID (UUID)", value=st.session_state.get(KEY_SELECTED_EXECUTION_ID) or "", key="wfg_lk_exec")
        with lk2:
            lookup_req_id = st.text_input("Request ID", placeholder="e.g. REQ-2026-00001", key="wfg_lk_req")
        with lk3:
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
    render_section_label("Approved Requests Awaiting Execution", tag="READY FOR DISPATCH")
    try:
        approved_list = client.list_requests(status="APPROVED", page=1, page_size=50).get("items") or []
    except ApiClientError as err:
        render_api_error(err, context="Approved Requests")
        approved_list = []

    if not approved_list:
        render_empty_state("No Approved Requests Pending Execution", "All approved requests have been dispatched or none are currently in APPROVED state.")
    else:
        pending_confirm = st.session_state.get(KEY_CONFIRM_ACTION)
        for item in approved_list:
            rid = str(item.get("request_id") or "")
            assigned_id = None
            try:
                det = client.get_request_detail(rid)
                assigned_id = (det.get("approval") or {}).get("approver_id")
            except ApiClientError:
                pass
            is_assignee = assigned_id == employee["employee_id"]

            with st.container(border=True):
                c1, c2 = st.columns([4.2, 1.9], vertical_alignment="center")
                with c1:
                    st.markdown(
                        f'<div style="border-left:3px solid #059669;padding-left:0.65rem;">'
                        f'<span class="wfg-mono" style="font-weight:600;">{html.escape(rid)}</span> &nbsp; '
                        f'{render_status_badge("APPROVED")} &nbsp; {html.escape(format_category(item.get("category")))} '
                        f'· <span class="wfg-mono" style="font-size:0.70rem;color:#6B6A65;">REQ: {html.escape(str(item.get("employee_id")))} · '
                        f'ASSIGNEE: {html.escape(str(assigned_id or "—"))}</span>'
                        f'<div style="font-size:0.78rem;color:#52525B;margin-top:0.15rem;">{html.escape(str(item.get("original_text_preview") or ""))}</div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                with c2:
                    if is_assignee:
                        if st.button("Execute (Simulated)", key=f"wfg_btn_exec_{rid}", width="stretch"):
                            st.session_state[KEY_CONFIRM_ACTION] = {"type": "execute", "request_id": rid}
                            st.rerun()
                    else:
                        st.markdown(
                            '<div class="wfg-mono" style="font-size:0.64rem;color:#6B6A65;text-align:right;'
                            'border:1px dashed #D4D3CC;padding:0.3rem 0.5rem;border-radius:2px;">'
                            'LOCKED · ASSIGNED APPROVER ONLY</div>',
                            unsafe_allow_html=True,
                        )

                if isinstance(pending_confirm, dict) and pending_confirm.get("type") == "execute" and pending_confirm.get("request_id") == rid:
                    st.info(f"Confirm **simulated** execution of **`{rid}`** via its registered mock adapter?")
                    note_key = f"wfg_exec_note_{rid}"
                    st.text_input("Operational note (optional)", key=note_key, max_chars=500)
                    cy, cn, _ = st.columns([1.6, 1.1, 4.1])
                    with cy:
                        if st.button("Confirm Execute", key=f"wfg_conf_exec_{rid}", width="stretch"):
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

    render_section_label("Accessible Executions", tag="FAILED · EXECUTING · COMPLETED")
    st.caption("Stages 1–8 expose no global `/api/executions` list endpoint; records below are discovered via `GET /api/requests` and filtered by backend authorization.")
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
        render_empty_state("No Accessible Executions", "No executed requests are visible for the active Operator Keycard.")
