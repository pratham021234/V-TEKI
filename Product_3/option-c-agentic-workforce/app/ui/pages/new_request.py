"""New Request natural-language intake page (Stage 9)."""

from __future__ import annotations

from typing import Any

import streamlit as st

from app.ui.api_client import ApiClientError, WorkFlowGuardAPIClient
from app.ui.components import (
    render_api_error,
    render_page_header,
    render_section_label,
    render_status_badge,
)
from app.ui.formatting import format_timestamp
from app.ui.state import (
    KEY_LAST_SUBMISSION,
    invalidate_scoped_cache,
    navigate_to,
)

_KEY_TEXT = "wfg_new_req_text"
_KEY_IDEM = "wfg_new_req_idem"

_EXAMPLES: dict[str, tuple[str, str]] = {
    "Invoice Payment": (
        "Include supplier name, invoice number, and amount with explicit currency (IDR or Rp).",
        "Please pay supplier PT Sinar Abadi invoice IDR 4,750,000. Invoice number INV-2026-408.",
    ),
    "System Access": (
        "Include target system name and desired access level (e.g., read-only, editor, administrator).",
        "Please grant me read-only access to Salesforce CRM for Q1 reporting.",
    ),
    "Leave Request": (
        "Include leave type, start date, end date (YYYY-MM-DD), and duration.",
        "Request annual leave from 2027-01-11 to 2027-01-13 (3 days).",
    ),
    "Equipment": (
        "Include equipment type, quantity, key specifications, and business justification.",
        "Request 1 replacement laptop with 16 GB RAM for backend development work.",
    ),
}


def _clear_new_request_form() -> None:
    st.session_state[_KEY_TEXT] = ""
    st.session_state[_KEY_IDEM] = ""
    st.session_state[KEY_LAST_SUBMISSION] = None


def render(client: WorkFlowGuardAPIClient, employee: dict[str, Any]) -> None:
    render_page_header(
        "New Request",
        "Submit a free-form employee request. The backend classifier and extractor determine category and policy routing.",
    )

    st.session_state.setdefault(_KEY_TEXT, "")
    st.session_state.setdefault(_KEY_IDEM, "")

    st.info(
        f"Submitting as **{employee['full_name']}** (`{employee['employee_id']}`) via "
        "`X-Employee-Id` header. Client-supplied roles and category overrides are never accepted by the backend."
    )

    render_section_label("Category Guidance & Realistic Examples")
    cols = st.columns(4)
    for idx, (label, (guidance, sample)) in enumerate(_EXAMPLES.items()):
        with cols[idx]:
            st.markdown(f"**{label}**")
            st.markdown(
                f'<div style="font-size:0.78rem;color:#64748B;min-height:3.4rem;line-height:1.35;">{guidance}</div>',
                unsafe_allow_html=True,
            )
            if st.button(f"Use {label} Example", key=f"wfg_example_{idx}", width="stretch"):
                st.session_state[_KEY_TEXT] = sample
                st.rerun()

    render_section_label("Submit Request")
    st.text_area(
        "Request description",
        key=_KEY_TEXT,
        height=140,
        placeholder="Describe your invoice payment, system access, leave, or equipment request in natural language...",
    )
    st.text_input(
        "Idempotency-Key header (optional)",
        key=_KEY_IDEM,
        placeholder="Optional stable key to protect retries from creating duplicate requests",
    )

    b_sub, b_clr, _ = st.columns([1.8, 1.2, 4])
    with b_sub:
        submit_clicked = st.button("Submit Request", type="primary", width="stretch", key="wfg_submit_req")
    with b_clr:
        st.button("Clear Form", width="stretch", key="wfg_clear_req", on_click=_clear_new_request_form)

    if submit_clicked:
        raw_text = st.session_state.get(_KEY_TEXT, "")
        idem_val = st.session_state.get(_KEY_IDEM, "").strip() or None
        try:
            with st.spinner("Submitting request to WorkFlowGuard API..."):
                res = client.submit_request(request_text=raw_text, idempotency_key=idem_val)
            invalidate_scoped_cache(st.session_state)
            st.session_state[KEY_LAST_SUBMISSION] = {
                "status_code": res.status_code,
                "data": res.data,
            }
        except ApiClientError as err:
            # Entered text is preserved automatically in session state!
            render_api_error(err, context="Request Submission")
            return

    last = st.session_state.get(KEY_LAST_SUBMISSION)
    if isinstance(last, dict) and isinstance(last.get("data"), dict):
        data = last["data"]
        is_dup = bool(data.get("is_duplicate"))
        rid = data.get("request_id")
        render_section_label("Submission Result")
        if is_dup:
            st.info(f"Idempotent replay (HTTP {last.get('status_code')}): returned existing request `{rid}` without creating a duplicate.")
        else:
            st.success(f"Request created (HTTP {last.get('status_code')}): `{rid}`")

        st.markdown(
            f'<div class="wfg-detail-card">'
            f'<strong>Request ID:</strong> <code>{rid}</code> &nbsp;·&nbsp; '
            f'{render_status_badge(data.get("status"))} &nbsp;·&nbsp; '
            f'<strong>Created:</strong> {format_timestamp(data.get("created_at"))}<br>'
            f'<span style="font-size:0.78rem;color:#64748B;">Idempotency Key: '
            f'<code>{data.get("idempotency_key")}</code> · Content Hash: '
            f'<code>{str(data.get("content_hash") or "")[:16]}…</code></span>'
            f"</div>",
            unsafe_allow_html=True,
        )
        c_open, c_cls, _ = st.columns([2, 2, 3])
        with c_open:
            if st.button("Open Request Detail", key="wfg_open_new_req", type="primary", width="stretch"):
                navigate_to(st.session_state, "Requests", request_id=rid)
                st.rerun()
        with c_cls:
            if st.button("Classify & Open Detail", key="wfg_classify_new_req", width="stretch"):
                try:
                    with st.spinner("Running backend classification & extraction..."):
                        client.classify_request(rid)
                    invalidate_scoped_cache(st.session_state)
                    navigate_to(st.session_state, "Requests", request_id=rid)
                    st.rerun()
                except ApiClientError as err:
                    render_api_error(err, context="Classify Request")
