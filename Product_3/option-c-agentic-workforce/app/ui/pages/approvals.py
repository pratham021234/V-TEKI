"""VIEW 04 — Approval Centre (Gatekeeper Desk)."""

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
    render_status_badge,
)
from app.ui.formatting import (
    format_category,
    format_idr,
    format_role,
    format_status_label,
    format_timestamp,
)
from app.ui.state import (
    KEY_CONFIRM_ACTION,
    invalidate_scoped_cache,
    navigate_to,
)


def _render_pending_queue(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    c_info, c_ref = st.columns([6.2, 1.4], vertical_alignment="center")
    with c_info:
        st.caption(
            f"Pending queue strictly scoped to **{employee['full_name']}** "
            f"(`{employee['employee_id']}`). Approval and execution are separate operations."
        )
    with c_ref:
        if st.button("Refresh Queue", key="wfg_app_refresh", width="stretch"):
            invalidate_scoped_cache(st.session_state)
            st.rerun()

    try:
        queue = client.get_my_pending_approvals(page=1, page_size=50)
    except ApiClientError as err:
        render_api_error(err, context="Pending Approvals")
        return

    items = queue.get("items") or []
    if not items:
        render_empty_state(
            "Gatekeeper Queue Clear",
            f"No pending approvals are currently assigned to {employee['employee_id']}.",
        )
        return

    pending_confirm = st.session_state.get(KEY_CONFIRM_ACTION)

    for item in items:
        rid = str(item.get("request_id") or "")
        submitter = item.get("submitter") or {}
        amount_display = (
            format_idr(item.get("amount"), item.get("currency"))
            if item.get("amount") is not None
            else (item.get("amount_text") or "—")
        )
        summary = item.get("extraction_summary") or {}
        summary_bits = [
            f"{k.replace('_', ' ').upper()}: {v}"
            for k, v in summary.items()
            if v is not None and str(v).strip() != ""
        ]

        with st.container(border=True):
            # Amber interlock header slip
            st.markdown(
                f'<div style="border-left:3px solid #D97706;padding-left:0.7rem;margin-bottom:0.5rem;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">'
                f'<div><span class="wfg-mono" style="font-size:0.9rem;font-weight:600;">{html.escape(rid)}</span> &nbsp; '
                f'{render_status_badge(item.get("status"))} &nbsp; '
                f'<span style="font-weight:600;">{html.escape(format_category(item.get("category")))}</span></div>'
                f'<div class="wfg-mono" style="font-size:0.78rem;font-weight:600;color:#18181B;">'
                f'{html.escape(amount_display) if amount_display != "—" else "NON-MONETARY"}</div>'
                f"</div>"
                f'<div class="wfg-mono" style="font-size:0.66rem;color:#6B6A65;margin-top:0.2rem;">'
                f'REQ: {html.escape(str(submitter.get("full_name", "—")))} ({html.escape(str(submitter.get("employee_id", "—")))}) · '
                f'ASSIGNED: {html.escape(format_timestamp(item.get("assigned_at")))} · '
                f'POLICY v{html.escape(str(item.get("policy_version")))} ({html.escape(format_role(item.get("required_role")))})'
                f"</div></div>",
                unsafe_allow_html=True,
            )

            col_meta, col_nav = st.columns([5.2, 1.3], vertical_alignment="top")
            with col_meta:
                if item.get("policy_reason"):
                    st.markdown(
                        f'<div style="font-size:0.80rem;color:#18181B;background:#EFEFEA;border:1px solid #D4D3CC;'
                        f'border-radius:2px;padding:0.4rem 0.6rem;margin-bottom:0.4rem;">'
                        f'<strong style="font-family:var(--wfg-font-mono);font-size:0.62rem;letter-spacing:0.06em;">POLICY REASON:</strong> '
                        f'{html.escape(str(item["policy_reason"]))}</div>',
                        unsafe_allow_html=True,
                    )
                if summary_bits:
                    st.markdown(
                        f'<div class="wfg-mono" style="font-size:0.66rem;color:#4F46E5;'
                        f'border:1px dashed #4F46E5;padding:0.28rem 0.55rem;border-radius:2px;margin-bottom:0.45rem;">'
                        f'EXTRACTED · {html.escape("  ·  ".join(summary_bits[:6]))}</div>',
                        unsafe_allow_html=True,
                    )
            with col_nav:
                if st.button("Inspect", key=f"wfg_app_view_{rid}", width="stretch"):
                    navigate_to(st.session_state, "Requests", request_id=rid)
                    st.rerun()

            if submitter.get("employee_id") == employee["employee_id"]:
                st.markdown(
                    '<div class="wfg-receipt-err" style="--wfg-err-color:#DC2626;">'
                    '<div class="wfg-receipt-head">ACCESS DENIED — SELF-APPROVAL PROHIBITED</div>'
                    '<div class="wfg-receipt-body">A requester may never approve their own request.</div></div>',
                    unsafe_allow_html=True,
                )
                continue

            comment_key = f"wfg_dec_comment_{rid}"
            st.text_input(
                "Decision comment (optional for approve · required for reject)",
                key=comment_key,
                max_chars=2000,
                placeholder="Enter review notes or mandatory rejection reason...",
            )

            b1, b2, _ = st.columns([1.4, 1.4, 4.2])
            with b1:
                if st.button("Approve", key=f"wfg_btn_app_{rid}", width="stretch"):
                    st.session_state[KEY_CONFIRM_ACTION] = {"type": "approve", "request_id": rid}
                    st.rerun()
            with b2:
                if st.button("Reject", key=f"wfg_btn_rej_{rid}", width="stretch"):
                    reason = (st.session_state.get(comment_key) or "").strip()
                    if not reason:
                        st.markdown(
                            '<div class="wfg-receipt-err" style="--wfg-err-color:#DC2626;">'
                            '<div class="wfg-receipt-head">VALIDATION REJECTED — COMMENT REQUIRED</div>'
                            '<div class="wfg-receipt-body">Provide a non-empty rejection reason before rejecting this request.</div></div>',
                            unsafe_allow_html=True,
                        )
                    else:
                        st.session_state[KEY_CONFIRM_ACTION] = {"type": "reject", "request_id": rid, "comment": reason}
                        st.rerun()

            if isinstance(pending_confirm, dict) and pending_confirm.get("request_id") == rid:
                action_type = pending_confirm.get("type")
                if action_type == "approve":
                    st.info(f"Confirm approval of **`{rid}`** as **`{employee['employee_id']}`**? (Execution remains a separate step.)")
                    cy, cn, _ = st.columns([1.5, 1.1, 4.2])
                    with cy:
                        if st.button("Confirm Approve", key=f"wfg_conf_app_{rid}", width="stretch"):
                            comment_val = (st.session_state.get(comment_key) or "").strip() or None
                            try:
                                res = client.approve_request(rid, comment=comment_val)
                                st.session_state[KEY_CONFIRM_ACTION] = None
                                invalidate_scoped_cache(st.session_state)
                                st.success(f"Approved `{res.get('request_id')}` (decision: {res.get('decision')}).")
                                st.rerun()
                            except ApiClientError as err:
                                st.session_state[KEY_CONFIRM_ACTION] = None
                                render_api_error(err, context="Approve Request")
                    with cn:
                        if st.button("Cancel", key=f"wfg_canc_app_{rid}", width="stretch"):
                            st.session_state[KEY_CONFIRM_ACTION] = None
                            st.rerun()
                elif action_type == "reject":
                    reason = pending_confirm.get("comment", "")
                    st.warning(f"Confirm rejection of **`{rid}`** with reason: *\"{reason}\"*?")
                    cy, cn, _ = st.columns([1.5, 1.1, 4.2])
                    with cy:
                        if st.button("Confirm Reject", key=f"wfg_conf_rej_{rid}", width="stretch"):
                            try:
                                res = client.reject_request(rid, comment=reason)
                                st.session_state[KEY_CONFIRM_ACTION] = None
                                invalidate_scoped_cache(st.session_state)
                                st.success(f"Rejected `{res.get('request_id')}` (decision: {res.get('decision')}).")
                                st.rerun()
                            except ApiClientError as err:
                                st.session_state[KEY_CONFIRM_ACTION] = None
                                render_api_error(err, context="Reject Request")
                    with cn:
                        if st.button("Cancel", key=f"wfg_canc_rej_{rid}", width="stretch"):
                            st.session_state[KEY_CONFIRM_ACTION] = None
                            st.rerun()


def _render_decision_history(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    try:
        hist = client.get_my_approval_history(page=1, page_size=50)
    except ApiClientError as err:
        render_api_error(err, context="Approval History")
        return

    items = hist.get("items") or []
    if not items:
        render_empty_state("No Decision History", f"No past decisions recorded for {employee['employee_id']}.")
        return

    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Request ID": i.get("request_id"),
                    "Category": format_category(i.get("category")),
                    "Requester": f"{i.get('submitter_name')} ({i.get('submitter_employee_id')})",
                    "Amount": format_idr(i.get("amount"), i.get("currency")) if i.get("amount") is not None else "—",
                    "Decision": format_status_label(i.get("decision")),
                    "Current Status": format_status_label(i.get("request_status")),
                    "Decided (UTC)": format_timestamp(i.get("decided_at")),
                    "Comment": i.get("decision_comment") or "—",
                }
                for i in items
            ]
        ),
        width="stretch",
        hide_index=True,
    )


def render(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    render_page_header(
        "Approval Centre",
        f"Authorization gatekeeper desk for {employee['full_name']} ({employee['employee_id']} · {format_role(employee['role'])}).",
        eyebrow="GATEKEEPER DESK / HUMAN AUTHORIZATION",
        meta=f"ASSIGNEE: {employee['employee_id']}",
    )
    tab_pending, tab_history = st.tabs(["Pending Queue", "Decision History"])
    with tab_pending:
        _render_pending_queue(client, employee)
    with tab_history:
        _render_decision_history(client, employee)
