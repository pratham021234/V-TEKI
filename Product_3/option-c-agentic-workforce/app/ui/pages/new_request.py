"""VIEW 03 — Intake Terminal (New Request)."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import ApiClientError, WorkFlowGuardAPIClient
from app.ui.components import (
    render_api_error,
    render_kv_rows,
    render_page_header,
    render_section_label,
    render_status_badge,
)
from app.ui.formatting import format_role, format_timestamp
from app.ui.state import (
    KEY_LAST_SUBMISSION,
    invalidate_scoped_cache,
    navigate_to,
)

_KEY_TEXT = "wfg_new_req_text"
_KEY_IDEM = "wfg_new_req_idem"

_EXAMPLES: dict[str, tuple[str, str]] = {
    "Invoice Payment": (
        "Supplier name, invoice number, explicit currency (IDR / Rp).",
        "Please pay supplier PT Sinar Abadi invoice IDR 4,750,000. Invoice number INV-2026-408.",
    ),
    "System Access": (
        "Target system name and requested access level.",
        "Please grant me read-only access to Salesforce CRM for Q1 reporting.",
    ),
    "Leave Request": (
        "Leave type, start date, end date (YYYY-MM-DD), duration.",
        "Request annual leave from 2027-01-11 to 2027-01-13 (3 days).",
    ),
    "Equipment": (
        "Equipment type, quantity, specs, justification.",
        "Request 1 replacement laptop with 16 GB RAM for backend development work.",
    ),
}


def _clear_new_request_form() -> None:
    st.session_state[_KEY_TEXT] = ""
    st.session_state[_KEY_IDEM] = ""
    st.session_state[KEY_LAST_SUBMISSION] = None


def _load_example_text(sample: str) -> None:
    st.session_state[_KEY_TEXT] = sample


def render(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    render_page_header(
        "Intake Terminal",
        "Submit a free-form employee request into the policy-governed workflow pipeline.",
        eyebrow="INTAKE / UNTRUSTED INPUT SLOT",
    )

    # Clear process sequence diagram (informational only — never auto-approves)
    st.markdown(
        '<div class="wfg-flow-strip">'
        '<span class="wfg-flow-step">01 · INTAKE</span>'
        '<span class="wfg-flow-arrow">→</span>'
        '<span class="wfg-flow-step wfg-flow-step-indigo">02 · EXTRACTION</span>'
        '<span class="wfg-flow-arrow">→</span>'
        '<span class="wfg-flow-step wfg-flow-step-ink">03 · POLICY EVALUATION</span>'
        '<span class="wfg-flow-arrow">→</span>'
        '<span class="wfg-flow-step wfg-flow-step-amber">04 · HUMAN APPROVAL</span>'
        '<span style="margin-left:auto;font-size:0.60rem;color:#6B6A65;">REQUEST TEXT CANNOT OVERRIDE POLICY</span>'
        "</div>",
        unsafe_allow_html=True,
    )

    st.session_state.setdefault(_KEY_TEXT, "")
    st.session_state.setdefault(_KEY_IDEM, "")

    left, right = st.columns([1.65, 1.0], gap="large")

    with left:
        render_section_label("Natural Language Request", tag="INSET INPUT TRAY")
        st.text_area(
            "Request description",
            key=_KEY_TEXT,
            height=195,
            placeholder="Describe an invoice payment, system access, leave, or equipment request in ordinary language...",
        )
        st.text_input(
            "Idempotency-Key header (optional)",
            key=_KEY_IDEM,
            placeholder="Stable client key to protect retries against duplicate creation",
        )
        b_sub, b_clr, _ = st.columns([2.0, 1.3, 2.5])
        with b_sub:
            submit_clicked = st.button("Submit Request", type="primary", width="stretch", key="wfg_submit_req")
        with b_clr:
            st.button("Clear Form", width="stretch", key="wfg_clear_req", on_click=_clear_new_request_form)

    with right:
        render_section_label("Active Operator & Rules", tag="HEADER IDENTITY")
        st.markdown(
            '<div class="wfg-zone-policy">'
            '<div class="wfg-zone-eyebrow wfg-zone-eyebrow-ink">SUBMITTER CONTEXT</div>'
            + render_kv_rows(
                [
                    ("Operator", str(employee["full_name"])),
                    ("Employee ID", str(employee["employee_id"])),
                    ("Role (DB)", format_role(employee["role"])),
                    ("Department", str(employee["department"])),
                    ("Auth Header", "X-Employee-Id (dev)"),
                ]
            )
            + '<div style="margin-top:0.45rem;font-size:0.72rem;color:#6B6A65;">'
            "Roles and categories cannot be overridden from the intake form. "
            "Backend classification and policy evaluation run independently."
            "</div></div>",
            unsafe_allow_html=True,
        )

        render_section_label("Illustrative Examples", tag="LOAD INTO TRAY")
        ex_cols = st.columns(2)
        for idx, (label, (guidance, sample)) in enumerate(_EXAMPLES.items()):
            with ex_cols[idx % 2]:
                st.button(
                    f"{label}",
                    key=f"wfg_example_{idx}",
                    width="stretch",
                    on_click=_load_example_text,
                    args=(sample,),
                )
                st.caption(guidance)

    if submit_clicked:
        raw_text = st.session_state.get(_KEY_TEXT, "")
        idem_val = st.session_state.get(_KEY_IDEM, "").strip() or None
        try:
            with st.spinner("Persisting request via WorkFlowGuard API..."):
                res = client.submit_request(request_text=raw_text, idempotency_key=idem_val)
            invalidate_scoped_cache(st.session_state)
            st.session_state[KEY_LAST_SUBMISSION] = {
                "status_code": res.status_code,
                "data": res.data,
            }
        except ApiClientError as err:
            render_api_error(err, context="Request Submission")
            return

    last = st.session_state.get(KEY_LAST_SUBMISSION)
    if isinstance(last, dict) and isinstance(last.get("data"), dict):
        data = last["data"]
        is_dup = bool(data.get("is_duplicate"))
        rid = str(data.get("request_id") or "")
        accent = "#D97706" if is_dup else "#059669"
        verdict_lbl = "IDEMPOTENT REPLAY · EXISTING RECORD" if is_dup else f"REQUEST ACCEPTED · HTTP {last.get('status_code')}"
        render_section_label("Intake Receipt", tag=verdict_lbl)
        st.markdown(
            f'<div class="wfg-detail-card" style="border-left:3px solid {accent};">'
            f'<div style="display:flex;align-items:center;gap:0.6rem;margin-bottom:0.45rem;">'
            f'{render_status_badge(data.get("status"))}'
            f'<span class="wfg-mono" style="font-size:0.95rem;font-weight:600;">{html.escape(rid)}</span>'
            f"</div>"
            + render_kv_rows(
                [
                    ("Created (UTC)", format_timestamp(data.get("created_at"))),
                    ("Idempotency Key", str(data.get("idempotency_key") or "—")),
                    ("Content Hash", f"{str(data.get('content_hash') or '')[:24]}…"),
                    ("Duplicate Replay", "YES" if is_dup else "NO"),
                ]
            )
            + "</div>",
            unsafe_allow_html=True,
        )
        c_open, c_cls, _ = st.columns([2, 2.2, 3])
        with c_open:
            if st.button("Open Request Inspector", key="wfg_open_new_req", type="primary", width="stretch"):
                navigate_to(st.session_state, "Requests", request_id=rid)
                st.rerun()
        with c_cls:
            if st.button("Classify & Open Inspector", key="wfg_classify_new_req", width="stretch"):
                try:
                    with st.spinner("Running backend classification & extraction..."):
                        client.classify_request(rid)
                    invalidate_scoped_cache(st.session_state)
                    navigate_to(st.session_state, "Requests", request_id=rid)
                    st.rerun()
                except ApiClientError as err:
                    render_api_error(err, context="Classify Request")
