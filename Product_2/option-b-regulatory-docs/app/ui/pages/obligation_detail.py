"""Obligation Detail and human review workflow page (calls real FastAPI review endpoint)."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.components.tables import format_timestamp
from app.ui.state import navigate_to


def render_obligation_detail(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    obligation_id = st.session_state.get("selected_obligation_id")
    if st.button("← Back to Obligation Register"):
        st.session_state.pop("review_feedback", None)
        navigate_to(st.session_state, "Obligation Register")
        st.rerun()

    if not obligation_id:
        render_page_header("Obligation Detail", "Select an obligation from the register.", identity)
        st.info("No obligation is currently selected.")
        return

    try:
        obl = client.get_obligation(obligation_id)
    except RegIntelAPIError as exc:
        render_page_header("Obligation Detail", f"Requested: {obligation_id}", identity)
        render_api_error(exc.message, status_code=exc.status_code)
        return

    render_page_header(
        f"Obligation — {obl['obligation_id']}",
        f"Source: {obl['document_id']} · {obl['section_ref']}",
        identity,
    )

    feedback = st.session_state.pop("review_feedback", None)
    if feedback:
        st.success(feedback)

    left, right = st.columns([1.65, 1.05])
    with left:
        conf_label = f"Conf {float(obl['confidence']):.2f} ({format_label(obl.get('confidence_level'))})"
        st.markdown(
            f'<div class="ri-panel">'
            f'<div class="ri-panel-title">Extracted Normative Record</div>'
            f'<div style="margin-bottom:0.55rem;">'
            f'{badge_html(obl["obligation_type"])} '
            f'{badge_html(obl["review_status"])} '
            f'{badge_html(obl.get("confidence_level"), label=conf_label)} '
            f'{badge_html(obl["access_level"])}'
            f'</div>'
            f'<div style="font-size:0.78rem;color:#475569;font-weight:600;margin-top:0.5rem;">Exact Original Wording (Immutable)</div>'
            f'<div class="ri-source-box" style="margin-top:0.25rem;">{html.escape(obl["wording"])}</div>'
            f'<div style="font-size:0.78rem;color:#475569;font-weight:600;margin-top:0.7rem;">Normalized Summary</div>'
            f'<div style="font-size:0.86rem;color:#0F172A;margin-top:0.2rem;">{html.escape(obl["normalized_summary"])}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Provenance & timing details
        dl_block = "No timing expression extracted."
        if obl.get("deadline_text"):
            norm = obl.get("deadline_normalized") or {}
            norm_summary = (
                f"{norm.get('value')} {norm.get('unit')}"
                if norm.get("value") is not None
                else (norm.get("date_iso") or "Unnormalized")
            )
            dl_block = (
                f"{badge_html(obl.get('deadline_type'))} "
                f"<strong>{html.escape(str(obl['deadline_text']))}</strong> "
                f"(Normalized: <code>{html.escape(str(norm_summary))}</code>)"
            )

        unc_block = html.escape(obl["uncertainty_reason"]) if obl.get("uncertainty_reason") else "None"
        st.markdown(
            f'<div class="ri-panel">'
            f'<div class="ri-panel-title">Source Traceability & Timing Metadata</div>'
            f'<div style="font-size:0.84rem;line-height:1.7;">'
            f'<strong>Document:</strong> <code>{html.escape(obl["document_id"])}</code><br>'
            f'<strong>Section:</strong> <code>{html.escape(obl["section_ref"])}</code><br>'
            f'<strong>Statement ID:</strong> <code>{html.escape(str(obl.get("statement_id") or "—"))}</code><br>'
            f'<strong>Offsets:</strong> <code>[{obl["start_offset"]}, {obl["end_offset"]})</code> (zero-based, half-open)<br>'
            f'<strong>Source SHA-256:</strong> <code>{html.escape(obl["source_hash"][:24])}…</code><br>'
            f'<strong>Timing:</strong> {dl_block}<br>'
            f'<strong>Review Required:</strong> {"Yes" if obl.get("review_required") else "No"}<br>'
            f'<strong>Uncertainty Reason:</strong> {unc_block}'
            f'</div></div>',
            unsafe_allow_html=True,
        )

        if st.button(f"Open {obl['section_ref']} in Document Reader"):
            navigate_to(
                st.session_state,
                "Document Reader",
                document_id=obl["document_id"],
                section_ref=obl["section_ref"],
            )
            st.rerun()

    with right:
        st.markdown(
            f'<div class="ri-panel">'
            f'<div class="ri-panel-title">Current Review Record</div>'
            f'<div style="font-size:0.83rem;line-height:1.7;">'
            f'<strong>Status:</strong> {badge_html(obl["review_status"])}<br>'
            f'<strong>Reviewed By:</strong> {html.escape(str(obl.get("reviewed_by") or "—"))}<br>'
            f'<strong>Reviewed At:</strong> {html.escape(format_timestamp(obl.get("reviewed_at")))}<br>'
            f'<strong>Review Note:</strong> {html.escape(str(obl.get("review_note") or "—"))}'
            f'</div></div>',
            unsafe_allow_html=True,
        )

        st.markdown('<div class="ri-section-heading">Submit Review Decision</div>', unsafe_allow_html=True)
        if identity.get("role") == "viewer":
            st.info(
                "The **Viewer** role has read-only access and cannot submit review decisions. "
                "Switch to **Analyst** or **Compliance Officer** to review authorized obligations. "
                "*(Enforced server-side via HTTP 403.)*"
            )
        else:
            st.caption(
                "Calls `POST /api/v1/obligations/{id}/review`. Original extracted wording, "
                "classification, and offsets are preserved verbatim."
            )
            action_label = st.selectbox(
                "Decision",
                options=["approved", "rejected", "needs_clarification"],
                format_func=lambda v: {
                    "approved": "Approve Obligation",
                    "rejected": "Reject Obligation",
                    "needs_clarification": "Mark Needs Clarification",
                }[v],
                key=f"review_action_{obligation_id}",
            )
            note_hint = (
                "Optional reviewer note."
                if action_label == "approved"
                else "Required rationale explaining rejection or clarification needed."
            )
            note_value = st.text_area(
                "Reviewer Note",
                placeholder=note_hint,
                max_chars=1000,
                key=f"review_note_{obligation_id}",
            )
            if st.button("Submit Review Decision", type="primary", use_container_width=True):
                if action_label in {"rejected", "needs_clarification"} and not note_value.strip():
                    st.warning("A non-empty reviewer note is required for this decision.")
                else:
                    try:
                        res = client.submit_obligation_review(
                            obligation_id,
                            status=action_label,
                            note=note_value.strip() or None,
                        )
                        st.session_state["review_feedback"] = (
                            f"Review recorded: {format_label(res['previous_status'])} → "
                            f"{format_label(res['new_status'])} by {res['reviewed_by']} "
                            f"(source verified: {res['source_verified']})."
                        )
                        st.rerun()
                    except RegIntelAPIError as exc:
                        render_api_error(exc.message, status_code=exc.status_code)
