"""Request management list and full detail page (Stage 9)."""

from __future__ import annotations

from datetime import date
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
    format_idr,
    format_role,
    format_status_label,
    format_timestamp,
)
from app.ui.state import (
    KEY_SELECTED_REQUEST_ID,
    invalidate_scoped_cache,
    navigate_to,
)

_CATEGORIES = ("All", "invoice", "system_access", "leave", "equipment", "unknown")
_STATUSES = (
    "All",
    "SUBMITTED",
    "VALIDATING",
    "NEEDS_INFO",
    "PENDING_APPROVAL",
    "APPROVED",
    "REJECTED",
    "EXECUTING",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
)


def _render_request_detail(client: WorkFlowGuardAPIClient, employee: dict[str, Any], request_id: str) -> None:
    top_l, top_r = st.columns([5, 1.5])
    with top_l:
        st.markdown(f"#### Request `{request_id}`")
    with top_r:
        if st.button("Refresh Detail", key="wfg_req_detail_refresh", width="stretch"):
            invalidate_scoped_cache(st.session_state)
            st.rerun()

    try:
        detail = client.get_request_detail(request_id)
    except ApiClientError as err:
        render_api_error(err, context=f"Request {request_id}")
        return

    status = detail.get("status")
    req_emp = detail.get("employee") or {}
    extraction = detail.get("extraction")
    policy = detail.get("policy_decision")
    approval = detail.get("approval")

    # Summary strip
    st.markdown(
        f'<div class="wfg-detail-card">'
        f'{render_status_badge(status)} &nbsp; '
        f'<strong>Category:</strong> {format_category(detail.get("category"))} &nbsp;·&nbsp; '
        f'<strong>Requester:</strong> {req_emp.get("full_name", "—")} ({req_emp.get("employee_id", "—")}) &nbsp;·&nbsp; '
        f'<strong>Created:</strong> {format_timestamp(detail.get("created_at"))}'
        f"</div>",
        unsafe_allow_html=True,
    )

    # Action controls for pre-approval workflow stages
    act_cols = st.columns([1.6, 1.8, 2.0, 2.0])
    if status in ("SUBMITTED", "VALIDATING", "NEEDS_INFO"):
        with act_cols[0]:
            label = "Reclassify & Extract" if extraction else "Classify & Extract"
            if st.button(label, key=f"wfg_classify_{request_id}", width="stretch"):
                try:
                    with st.spinner("Running deterministic classification and extraction..."):
                        client.classify_request(request_id, reclassify=bool(extraction))
                    invalidate_scoped_cache(st.session_state)
                    st.success("Classification and extraction completed.")
                    st.rerun()
                except ApiClientError as err:
                    render_api_error(err, context="Classify Request")
    if status in ("VALIDATING", "NEEDS_INFO") and extraction:
        with act_cols[1]:
            if st.button("Evaluate Policy & Route", key=f"wfg_eval_{request_id}", type="primary", width="stretch"):
                try:
                    with st.spinner("Evaluating deterministic approval policy..."):
                        res = client.evaluate_policy(request_id)
                    invalidate_scoped_cache(st.session_state)
                    st.success(f"Policy evaluated — status is now {res.get('status')}.")
                    st.rerun()
                except ApiClientError as err:
                    render_api_error(err, context="Evaluate Policy")
    if approval and approval.get("approver_id") == employee["employee_id"] and status == "PENDING_APPROVAL":
        with act_cols[2]:
            if st.button("Open in My Approvals", key=f"wfg_goto_app_{request_id}", width="stretch"):
                navigate_to(st.session_state, "My Approvals", request_id=request_id)
                st.rerun()
    if status in ("APPROVED", "FAILED", "COMPLETED"):
        with act_cols[3]:
            if st.button("Open in Execution Monitor", key=f"wfg_goto_exec_{request_id}", width="stretch"):
                navigate_to(st.session_state, "Execution Monitor", request_id=request_id)
                st.rerun()

    # Original request text
    render_section_label("Original Request Text (Immutable)")
    st.code(str(detail.get("original_text") or ""), language=None)

    # Extraction & Missing info
    col_ext, col_pol = st.columns(2)
    with col_ext:
        render_section_label("Structured Extraction")
        if not extraction:
            render_empty_state("Not Yet Extracted", "Run Classify & Extract to generate structured fields.")
        else:
            ext_rows = [
                ("Category", format_category(extraction.get("category"))),
                ("Rule Confidence", f"{float(extraction['confidence']):.2f}" if extraction.get("confidence") is not None else "N/A"),
                ("Requires Review", "Yes" if extraction.get("requires_review") else "No"),
            ]
            if extraction.get("amount") is not None:
                ext_rows.append(("Normalized Amount", format_idr(extraction.get("amount"), extraction.get("currency"))))
            if extraction.get("amount_text"):
                ext_rows.append(("Raw Amount Text", str(extraction.get("amount_text"))))
            if extraction.get("invoice_number"):
                ext_rows.append(("Invoice Number", str(extraction.get("invoice_number"))))
            if extraction.get("system_name"):
                ext_rows.append(("Target System", str(extraction.get("system_name"))))
            if extraction.get("leave_start_date"):
                ext_rows.append(("Leave Dates", f"{extraction.get('leave_start_date')} → {extraction.get('leave_end_date') or '—'}"))
            if extraction.get("leave_duration") is not None:
                ext_rows.append(("Leave Duration", f"{extraction.get('leave_duration')} day(s)"))
            if extraction.get("equipment_type"):
                ext_rows.append(("Equipment Type", str(extraction.get("equipment_type"))))
            ext_data = extraction.get("extracted_data") or {}
            if ext_data.get("requested_access_level"):
                ext_rows.append(("Requested Access Level", str(ext_data["requested_access_level"])))
            if ext_data.get("supplier_name"):
                ext_rows.append(("Supplier Name", str(ext_data["supplier_name"])))
            if ext_data.get("quantity") is not None:
                ext_rows.append(("Quantity", str(ext_data["quantity"])))

            st.dataframe(
                pd.DataFrame(ext_rows, columns=["Field", "Value"]),
                width="stretch",
                hide_index=True,
            )
            mon = extraction.get("monetary_normalization")
            if isinstance(mon, dict) and mon:
                st.caption(
                    f"Monetary normalization: **{mon.get('status', '—')}**"
                    + (f" ({mon.get('error_code')})" if mon.get("error_code") else "")
                )

            missing = detail.get("missing_fields") or []
            warnings = detail.get("warnings") or []
            if missing:
                st.warning(f"**Missing / Required Fields:** {', '.join(missing)}")
            for w in warnings:
                st.info(str(w))

    with col_pol:
        render_section_label("Policy Decision & Approval")
        if not policy:
            render_empty_state("No Policy Decision", "Evaluate policy once extraction is complete.")
        else:
            pol_rows = [
                ("Policy ID / Version", f"{policy.get('policy_id')} (v{policy.get('policy_version')})"),
                ("Decision", str(policy.get("decision"))),
                ("Rule Matched", str(policy.get("rule_matched") or "—")),
                ("Required Role", format_role(policy.get("required_approver_role"))),
                ("Assigned Approver", f"{policy.get('assigned_approver_name') or '—'} ({policy.get('assigned_approver_id') or '—'})"),
                ("Selection Strategy", str(policy.get("selection_strategy") or "—")),
                ("Human Intervention", "Required" if policy.get("requires_human_intervention") else "No"),
                ("Evaluated At", format_timestamp(policy.get("evaluated_at"))),
            ]
            st.dataframe(
                pd.DataFrame(pol_rows, columns=["Field", "Value"]),
                width="stretch",
                hide_index=True,
            )
            if policy.get("decision_reason"):
                st.caption(f"Reason: {policy['decision_reason']}")

        if approval:
            st.markdown(
                f'<div class="wfg-detail-card">'
                f'<strong>Approval Record:</strong> {render_status_badge(approval.get("decision"))} '
                f'&nbsp;·&nbsp; Approver: <strong>{approval.get("approver_id")}</strong> ({format_role(approval.get("approver_role"))})<br>'
                f'<span style="font-size:0.8rem;color:#475569;">Policy v{approval.get("policy_version")} '
                f'· Decided: {format_timestamp(approval.get("decided_at"))}</span>'
                + (
                    f'<br><span style="font-size:0.82rem;color:#334155;">Comment: {approval.get("decision_comment")}</span>'
                    if approval.get("decision_comment")
                    else ""
                )
                + "</div>",
                unsafe_allow_html=True,
            )

    # Execution summary (if present and caller is authorized)
    if status in ("APPROVED", "EXECUTING", "COMPLETED", "FAILED"):
        render_section_label("Simulated Execution Summary")
        try:
            ex = client.get_request_execution(request_id)
            render_simulation_disclaimer()
            st.markdown(
                f'<div class="wfg-detail-card">'
                f'{render_status_badge(ex.get("execution_status"))} &nbsp; '
                f'<strong>Adapter:</strong> <code>{ex.get("integration_name")}</code> &nbsp;·&nbsp; '
                f'<strong>Attempts:</strong> {ex.get("attempt_number")} / {ex.get("max_attempts")} &nbsp;·&nbsp; '
                f'<strong>Reference:</strong> <code>{ex.get("external_reference") or "—"}</code>'
                + (
                    f'<br><span style="color:#991B1B;font-size:0.82rem;">Latest Error: {ex.get("error_code")} — {ex.get("error_message")}</span>'
                    if ex.get("error_code")
                    else ""
                )
                + "</div>",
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
                                "Reference": a.get("external_reference") or "—",
                                "Error Code": a.get("error_code") or "—",
                                "Completed": format_timestamp(a.get("completed_at")),
                            }
                            for a in attempts
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )
        except ApiClientError as err:
            if err.status_code == 404:
                st.caption("No execution attempt has been initiated for this request yet.")
            else:
                render_api_error(err, context="Execution Summary")

    # Request audit timeline (restricted to requester or assigned approver)
    render_section_label("Audit Timeline")
    try:
        timeline = client.get_request_timeline(request_id)
        entries = timeline.get("entries") or []
        if not entries:
            render_empty_state("No Audit Events", "No audit events recorded for this request.")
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
            st.caption(str(timeline.get("missing_event_note") or ""))
    except ApiClientError as err:
        render_api_error(err, context="Request Timeline")


def render(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    render_page_header(
        "Requests",
        "Browse persisted employee requests using backend filters and inspect full workflow details.",
    )

    f1, f2, f3, f4, f5 = st.columns([1.4, 1.5, 1.3, 1.2, 1.2])
    with f1:
        cat_choice = st.selectbox("Category", _CATEGORIES, key="wfg_req_cat")
    with f2:
        status_choice = st.selectbox("Status", _STATUSES, key="wfg_req_status")
    with f3:
        emp_filter = st.text_input("Requester ID", placeholder="e.g. EMP-001", key="wfg_req_emp")
    with f4:
        date_from_val: date | None = st.date_input("From (UTC)", value=None, key="wfg_req_from")
    with f5:
        date_to_val: date | None = st.date_input("To (UTC)", value=None, key="wfg_req_to")

    p1, p2, p3 = st.columns([1, 1, 4])
    with p1:
        page_size = st.selectbox("Per page", [10, 20, 50], index=1, key="wfg_req_pagesize")
    with p2:
        page = st.number_input("Page", min_value=1, value=1, step=1, key="wfg_req_page")
    with p3:
        st.markdown("<div style='height:1.65rem;'></div>", unsafe_allow_html=True)
        if st.button("Refresh List", key="wfg_req_refresh"):
            invalidate_scoped_cache(st.session_state)
            st.rerun()

    try:
        listing = client.list_requests(
            category=None if cat_choice == "All" else cat_choice,
            status=None if status_choice == "All" else status_choice,
            employee_id=emp_filter or None,
            date_from=date_from_val.isoformat() if date_from_val else None,
            date_to=date_to_val.isoformat() if date_to_val else None,
            page=int(page),
            page_size=int(page_size),
        )
    except ApiClientError as err:
        render_api_error(err, context="List Requests")
        return

    items = listing.get("items") or []
    total = int(listing.get("total", 0))
    total_pages = int(listing.get("total_pages", 0))

    st.caption(
        f"Showing {len(items)} of {total} requests (page {listing.get('page', 1)} of {max(total_pages, 1)}). "
        "Note: Assigned approver and normalized monetary amount are loaded in Request Detail (not returned on the list endpoint)."
    )

    if not items:
        render_empty_state("No Matching Requests", "Adjust filters or submit a new request from the New Request page.")
    else:
        df = pd.DataFrame(
            [
                {
                    "Request ID": r.get("request_id"),
                    "Category": format_category(r.get("category")),
                    "Requester": f"{r.get('employee_name')} ({r.get('employee_id')})",
                    "Status": format_status_label(r.get("status")),
                    "Review": "Yes" if r.get("requires_review") else ("No" if r.get("requires_review") is False else "—"),
                    "Created (UTC)": format_timestamp(r.get("created_at")),
                    "Preview": r.get("original_text_preview"),
                }
                for r in items
            ]
        )
        st.dataframe(df, width="stretch", hide_index=True)

        available_ids = [r["request_id"] for r in items if r.get("request_id")]
        current_sel = st.session_state.get(KEY_SELECTED_REQUEST_ID)
        select_options = available_ids if not current_sel or current_sel in available_ids else [current_sel] + available_ids
        default_idx = select_options.index(current_sel) if current_sel in select_options else 0
        chosen = st.selectbox("Inspect Request Detail", options=select_options, index=default_idx, key="wfg_req_picker")
        if chosen:
            st.session_state[KEY_SELECTED_REQUEST_ID] = chosen

    selected_id = st.session_state.get(KEY_SELECTED_REQUEST_ID)
    if selected_id:
        st.divider()
        _render_request_detail(client, employee, selected_id)
