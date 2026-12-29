"""My Approvals queue, decision actions, and history page (Stage 9)."""

from __future__ import annotations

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
    c_info, c_ref = st.columns([6, 1.5])
    with c_info:
        st.caption(
            f"Showing pending approvals strictly assigned to **{employee['full_name']}** "
            f"(`{employee['employee_id']}`). Backend authorization enforces exact assignee matching."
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
            "No Pending Approvals",
            f"There are currently no requests awaiting approval by {employee['employee_id']}.",
        )
        return

    pending_confirm = st.session_state.get(KEY_CONFIRM_ACTION)

    for item in items:
        rid = item.get("request_id")
        submitter = item.get("submitter") or {}
        amount_display = (
            format_idr(item.get("amount"), item.get("currency"))
            if item.get("amount") is not None
            else (item.get("amount_text") or "—")
        )
        with st.container(border=True):
            h_left, h_right = st.columns([4, 1.5])
            with h_left:
                st.markdown(
                    f"**`{rid}`** &nbsp; {render_status_badge(item.get('status'))} &nbsp; "
                    f"· **{format_category(item.get('category'))}**",
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"Requester: {submitter.get('full_name', '—')} ({submitter.get('employee_id', '—')}) "
                    f"· Assigned: {format_timestamp(item.get('assigned_at'))} "
                    f"· Policy v{item.get('policy_version')} ({format_role(item.get('required_role'))})"
                )
            with h_right:
                if st.button("View Detail", key=f"wfg_app_view_{rid}", width="stretch"):
                    navigate_to(st.session_state, "Requests", request_id=rid)
                    st.rerun()

            if amount_display != "—":
                st.write(f"**Amount:** {amount_display}")
            if item.get("policy_reason"):
                st.write(f"**Policy Reason:** {item['policy_reason']}")

            summary = item.get("extraction_summary") or {}
            if summary:
                summary_bits = [f"{k.replace('_', ' ').title()}: {v}" for k, v in summary.items() if v is not None and str(v).strip() != ""]
                if summary_bits:
                    st.caption("Extracted: " + " · ".join(summary_bits[:6]))

            # Guard against UI self-approval action even though backend always enforces it.
            is_self = submitter.get("employee_id") == employee["employee_id"]
            if is_self:
                st.warning("Self-approval is prohibited by policy.")
                continue

            comment_key = f"wfg_dec_comment_{rid}"
            st.text_input(
                "Decision comment (optional for approve, required for reject)",
                key=comment_key,
                max_chars=2000,
                placeholder="Enter review notes or mandatory rejection reason...",
            )

            b1, b2, _ = st.columns([1.4, 1.4, 4])
            with b1:
                if st.button("Approve", key=f"wfg_btn_app_{rid}", type="primary", width="stretch"):
                    st.session_state[KEY_CONFIRM_ACTION] = {"type": "approve", "request_id": rid}
                    st.rerun()
            with b2:
                if st.button("Reject", key=f"wfg_btn_rej_{rid}", width="stretch"):
                    reason = (st.session_state.get(comment_key) or "").strip()
                    if not reason:
                        st.error("A non-empty rejection comment is required before rejecting.")
                    else:
                        st.session_state[KEY_CONFIRM_ACTION] = {"type": "reject", "request_id": rid, "comment": reason}
                        st.rerun()

            # Explicit confirmation step before calling mutating decision endpoints.
            if isinstance(pending_confirm, dict) and pending_confirm.get("request_id") == rid:
                action_type = pending_confirm.get("type")
                if action_type == "approve":
                    st.info(f"Confirm approval of **`{rid}`** as **{employee['employee_id']}**?")
                    c_yes, c_no, _ = st.columns([1.4, 1.2, 4])
                    with c_yes:
                        if st.button("Confirm Approve", key=f"wfg_conf_app_{rid}", type="primary", width="stretch"):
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
                    with c_no:
                        if st.button("Cancel", key=f"wfg_canc_app_{rid}", width="stretch"):
                            st.session_state[KEY_CONFIRM_ACTION] = None
                            st.rerun()
                elif action_type == "reject":
                    reason = pending_confirm.get("comment", "")
                    st.warning(f"Confirm rejection of **`{rid}`** with reason: *\"{reason}\"*?")
                    c_yes, c_no, _ = st.columns([1.4, 1.2, 4])
                    with c_yes:
                        if st.button("Confirm Reject", key=f"wfg_conf_rej_{rid}", type="primary", width="stretch"):
                            try:
                                res = client.reject_request(rid, comment=reason)
                                st.session_state[KEY_CONFIRM_ACTION] = None
                                invalidate_scoped_cache(st.session_state)
                                st.success(f"Rejected `{res.get('request_id')}` (decision: {res.get('decision')}).")
                                st.rerun()
                            except ApiClientError as err:
                                st.session_state[KEY_CONFIRM_ACTION] = None
                                render_api_error(err, context="Reject Request")
                    with c_no:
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

    df = pd.DataFrame(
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
    )
    st.dataframe(df, width="stretch", hide_index=True)


def render(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    render_page_header(
        "My Approvals",
        "Review requests assigned strictly to your identity and record authorized human decisions.",
    )
    tab_pending, tab_history = st.tabs(["Pending Queue", "Decision History"])
    with tab_pending:
        _render_pending_queue(client, employee)
    with tab_history:
        _render_decision_history(client, employee)
