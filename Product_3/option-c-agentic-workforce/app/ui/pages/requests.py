"""VIEW 02 — Request Registry & 3-Zone Request Inspector."""

from __future__ import annotations

import html
from datetime import date
from typing import Any

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiClientError, WorkFlowGuardAPIClient
from app.ui.components import (
    render_api_error,
    render_empty_state,
    render_kv_rows,
    render_page_header,
    render_section_label,
    render_simulation_disclaimer,
    render_status_badge,
    render_vertical_timeline,
)
from app.ui.formatting import (
    format_category,
    format_duration_ms,
    format_idr,
    format_role,
    format_status_label,
    format_timestamp,
    get_status_accent,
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


def _render_registry_rows(items: list[dict[str, Any]]) -> None:
    """Compact registry table with 3px semantic left-edge state indicator."""
    body_rows = []
    for r in items:
        st_code = r.get("status")
        accent = get_status_accent(st_code)
        rev = "YES" if r.get("requires_review") else ("NO" if r.get("requires_review") is False else "—")
        rev_color = "#D97706" if rev == "YES" else "#6B6A65"
        body_rows.append(
            f"<tr>"
            f'<td class="wfg-reg-edge" style="background:{accent};"></td>'
            f'<td class="wfg-mono" style="font-weight:600;white-space:nowrap;">{html.escape(str(r.get("request_id") or ""))}</td>'
            f'<td style="white-space:nowrap;">{html.escape(format_category(r.get("category")))}</td>'
            f'<td style="white-space:nowrap;">{html.escape(str(r.get("employee_name") or "—"))} '
            f'<span class="wfg-mono" style="color:#6B6A65;font-size:0.70rem;">({html.escape(str(r.get("employee_id") or ""))})</span></td>'
            f'<td>{render_status_badge(st_code)}</td>'
            f'<td class="wfg-mono" style="font-size:0.68rem;font-weight:600;color:{rev_color};">{rev}</td>'
            f'<td class="wfg-mono" style="font-size:0.70rem;color:#6B6A65;white-space:nowrap;">{html.escape(format_timestamp(r.get("created_at")))}</td>'
            f'<td style="color:#52525B;max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{html.escape(str(r.get("original_text_preview") or ""))}</td>'
            f"</tr>"
        )
    st.markdown(
        '<div class="wfg-registry">'
        '<table class="wfg-reg-table">'
        "<thead><tr>"
        '<th style="width:4px;padding:0;"></th>'
        "<th>Request ID</th><th>Category</th><th>Requester</th>"
        "<th>Status</th><th>Review</th><th>Created (UTC)</th><th>Preview</th>"
        "</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        "</table></div>",
        unsafe_allow_html=True,
    )


def _render_request_detail(client: WorkFlowGuardAPIClient, employee: dict[str, Any], request_id: str) -> None:
    top_l, top_r = st.columns([5, 1.4], vertical_alignment="center")
    with top_l:
        render_section_label(f"Request Inspector · {request_id}", tag="3-ZONE FORENSIC VIEW")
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
    accent = get_status_accent(status)

    # Inspector identity strip
    st.markdown(
        f'<div class="wfg-detail-card" style="border-left:3px solid {accent};display:flex;'
        f'justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">'
        f'<div>{render_status_badge(status)} &nbsp; '
        f'<span class="wfg-mono" style="font-weight:600;">{html.escape(request_id)}</span> &nbsp;·&nbsp; '
        f'{html.escape(format_category(detail.get("category")))}</div>'
        f'<div class="wfg-mono" style="font-size:0.70rem;color:#6B6A65;">'
        f'REQ: {html.escape(str(req_emp.get("full_name", "—")))} ({html.escape(str(req_emp.get("employee_id", "—")))}) · '
        f'{html.escape(format_timestamp(detail.get("created_at")))}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    # Workflow action controls (identical backend conditions & permissions)
    act_cols = st.columns([1.8, 1.9, 2.0, 2.2])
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

    # ── ZONE A — RAW INTAKE (recessed paper tray) ─────────────────────────
    st.markdown(
        '<div class="wfg-zone-raw">'
        '<div class="wfg-zone-eyebrow wfg-zone-eyebrow-muted">ZONE A · ORIGINAL REQUEST / UNTRUSTED INPUT (IMMUTABLE)</div>'
        f'<div class="wfg-zone-raw-text">{html.escape(str(detail.get("original_text") or ""))}</div>'
        "</div>",
        unsafe_allow_html=True,
    )

    # ── ZONE B (Extraction) | ZONE C (Deterministic Policy & State) ──────
    col_ext, col_pol = st.columns(2)
    with col_ext:
        if not extraction:
            st.markdown(
                '<div class="wfg-zone-extraction">'
                '<div class="wfg-zone-eyebrow wfg-zone-eyebrow-indigo">ZONE B · EXTRACTION / INTERPRETED (NOT AUTHORIZATION)</div>'
                '<div style="font-size:0.80rem;color:#6B6A65;">Not yet extracted. Run Classify &amp; Extract to generate structured fields.</div>'
                "</div>",
                unsafe_allow_html=True,
            )
        else:
            ext_rows: list[tuple[str, str]] = [
                ("Category", format_category(extraction.get("category"))),
                ("Rule Score", f"{float(extraction['confidence']):.2f}" if extraction.get("confidence") is not None else "N/A"),
                ("Requires Review", "YES" if extraction.get("requires_review") else "NO"),
            ]
            if extraction.get("amount_text"):
                ext_rows.append(("Raw Amount Text", str(extraction.get("amount_text"))))
            if extraction.get("amount") is not None:
                ext_rows.append(("Normalized Amount", format_idr(extraction.get("amount"), extraction.get("currency"))))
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
                ext_rows.append(("Access Level", str(ext_data["requested_access_level"])))
            if ext_data.get("supplier_name"):
                ext_rows.append(("Supplier Name", str(ext_data["supplier_name"])))
            if ext_data.get("quantity") is not None:
                ext_rows.append(("Quantity", str(ext_data["quantity"])))
            mon = extraction.get("monetary_normalization")
            if isinstance(mon, dict) and mon:
                mon_txt = str(mon.get("status") or "—")
                if mon.get("error_code"):
                    mon_txt += f" ({mon['error_code']})"
                ext_rows.append(("Monetary Parse", mon_txt))

            st.markdown(
                '<div class="wfg-zone-extraction">'
                '<div class="wfg-zone-eyebrow wfg-zone-eyebrow-indigo">ZONE B · EXTRACTION / INTERPRETED (NOT AUTHORIZATION)</div>'
                f"{render_kv_rows(ext_rows)}"
                "</div>",
                unsafe_allow_html=True,
            )

            missing = detail.get("missing_fields") or []
            warnings = detail.get("warnings") or []
            if missing:
                st.warning(f"**Missing / Required Fields:** {', '.join(missing)}")
            for w in warnings:
                st.info(str(w))

    with col_pol:
        if not policy:
            st.markdown(
                '<div class="wfg-zone-policy">'
                '<div class="wfg-zone-eyebrow wfg-zone-eyebrow-ink">ZONE C · POLICY &amp; DETERMINISTIC STATE</div>'
                '<div style="font-size:0.80rem;color:#6B6A65;">No policy decision persisted yet. Evaluate policy once extraction completes.</div>'
                "</div>",
                unsafe_allow_html=True,
            )
        else:
            pol_rows: list[tuple[str, str]] = [
                ("Policy", f"{policy.get('policy_id')} · v{policy.get('policy_version')}"),
                ("Verdict", str(policy.get("decision"))),
                ("Rule Matched", str(policy.get("rule_matched") or "—")),
                ("Required Role", format_role(policy.get("required_approver_role"))),
                ("Assigned Approver", f"{policy.get('assigned_approver_name') or '—'} ({policy.get('assigned_approver_id') or '—'})"),
                ("Strategy", str(policy.get("selection_strategy") or "—")),
                ("Human Intervention", "REQUIRED" if policy.get("requires_human_intervention") else "NO"),
                ("Evaluated (UTC)", format_timestamp(policy.get("evaluated_at"))),
            ]
            reason_html = (
                f'<div style="margin-top:0.45rem;padding-top:0.4rem;border-top:1px solid #D4D3CC;'
                f'font-size:0.76rem;color:#3F3F46;"><strong>Reason:</strong> {html.escape(str(policy["decision_reason"]))}</div>'
                if policy.get("decision_reason")
                else ""
            )
            st.markdown(
                '<div class="wfg-zone-policy">'
                '<div class="wfg-zone-eyebrow wfg-zone-eyebrow-ink">ZONE C · POLICY &amp; DETERMINISTIC STATE</div>'
                f"{render_kv_rows(pol_rows)}{reason_html}"
                "</div>",
                unsafe_allow_html=True,
            )

        if approval:
            app_accent = get_status_accent(approval.get("decision"))
            comment_html = (
                f'<div style="font-size:0.78rem;color:#3F3F46;margin-top:0.25rem;">Comment: {html.escape(str(approval["decision_comment"]))}</div>'
                if approval.get("decision_comment")
                else ""
            )
            st.markdown(
                f'<div class="wfg-detail-card" style="border-left:3px solid {app_accent};">'
                f'<div class="wfg-zone-eyebrow wfg-zone-eyebrow-muted">APPROVAL RECORD (SEPARATE FROM POLICY)</div>'
                f'{render_status_badge(approval.get("decision"))} &nbsp; '
                f'<span class="wfg-mono" style="font-size:0.75rem;font-weight:600;">{html.escape(str(approval.get("approver_id")))}</span> '
                f'<span style="font-size:0.74rem;color:#6B6A65;">({html.escape(format_role(approval.get("approver_role")))}) · '
                f'v{html.escape(str(approval.get("policy_version")))} · '
                f'{html.escape(format_timestamp(approval.get("decided_at")))}</span>'
                f"{comment_html}</div>",
                unsafe_allow_html=True,
            )

    # ── Execution summary (if present & caller authorized) ────────────────
    if status in ("APPROVED", "EXECUTING", "COMPLETED", "FAILED"):
        render_section_label("Simulated Execution Status", tag="MOCK ADAPTER")
        try:
            ex = client.get_request_execution(request_id)
            render_simulation_disclaimer()
            ex_accent = get_status_accent(ex.get("execution_status"))
            err_html = (
                f'<div style="color:#991B1B;font-family:var(--wfg-font-mono);font-size:0.74rem;margin-top:0.4rem;">'
                f'ERROR: {html.escape(str(ex.get("error_code")))} — {html.escape(str(ex.get("error_message") or ""))}</div>'
                if ex.get("error_code")
                else ""
            )
            st.markdown(
                f'<div class="wfg-exec-panel" style="--wfg-exec-accent:{ex_accent};">'
                f'{render_status_badge(ex.get("execution_status"))} &nbsp; '
                f'<span class="wfg-mono" style="font-weight:600;">{html.escape(str(ex.get("integration_name")))}</span>'
                f'<div class="wfg-exec-keys">'
                f'<div><div class="wfg-exec-key-lbl">Execution ID</div><div class="wfg-exec-key-val">{html.escape(str(ex.get("execution_id")))}</div></div>'
                f'<div><div class="wfg-exec-key-lbl">Attempts</div><div class="wfg-exec-key-val">{ex.get("attempt_number")} / {ex.get("max_attempts")}</div></div>'
                f'<div><div class="wfg-exec-key-lbl">Simulated Ref</div><div class="wfg-exec-key-val">{html.escape(str(ex.get("external_reference") or "—"))}</div></div>'
                f"</div>{err_html}</div>",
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

    # ── Request Audit Timeline ────────────────────────────────────────────
    render_section_label("Request Audit Timeline", tag="APPEND-ONLY LOG")
    try:
        timeline = client.get_request_timeline(request_id)
        render_vertical_timeline(timeline.get("entries") or [])
        if timeline.get("missing_event_note"):
            st.caption(str(timeline["missing_event_note"]))
    except ApiClientError as err:
        render_api_error(err, context="Request Timeline")


def render(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    render_page_header(
        "Request Registry",
        "Incoming workforce requests and their current policy-governed state.",
        eyebrow="REGISTRY / REQUEST LEDGER",
    )

    with st.container(border=True):
        f1, f2, f3, f4, f5, f6, f7, f8 = st.columns(
            [1.3, 1.4, 1.2, 1.15, 1.15, 0.9, 0.85, 1.05],
            vertical_alignment="bottom",
        )
        with f1:
            cat_choice = st.selectbox("Category", _CATEGORIES, key="wfg_req_cat")
        with f2:
            status_choice = st.selectbox("Status", _STATUSES, key="wfg_req_status")
        with f3:
            emp_filter = st.text_input("Requester ID", placeholder="EMP-001", key="wfg_req_emp")
        with f4:
            date_from_val: date | None = st.date_input("From (UTC)", value=None, key="wfg_req_from")
        with f5:
            date_to_val: date | None = st.date_input("To (UTC)", value=None, key="wfg_req_to")
        with f6:
            page_size = st.selectbox("Rows", [10, 20, 50], index=1, key="wfg_req_pagesize")
        with f7:
            page = st.number_input("Page", min_value=1, value=1, step=1, key="wfg_req_page")
        with f8:
            if st.button("Refresh", key="wfg_req_refresh", width="stretch"):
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
        "Assigned approver and normalized monetary amount load inside the Request Inspector below."
    )

    if not items:
        render_empty_state("No Matching Requests", "Adjust filters or submit a request via the Intake Terminal.")
    else:
        _render_registry_rows(items)
        available_ids = [r["request_id"] for r in items if r.get("request_id")]
        current_sel = st.session_state.get(KEY_SELECTED_REQUEST_ID)
        select_options = available_ids if not current_sel or current_sel in available_ids else [current_sel] + available_ids
        default_idx = select_options.index(current_sel) if current_sel in select_options else 0
        chosen = st.selectbox("Open Request in Inspector", options=select_options, index=default_idx, key="wfg_req_picker")
        if chosen:
            st.session_state[KEY_SELECTED_REQUEST_ID] = chosen

    selected_id = st.session_state.get(KEY_SELECTED_REQUEST_ID)
    if selected_id:
        _render_request_detail(client, employee, selected_id)
