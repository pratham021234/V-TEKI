"""Verification Desk — focused Obligation Detail & Human Review workflow."""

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
    if st.button("← Back to Obligation Register", key="desk_back_btn"):
        st.session_state.pop("review_feedback", None)
        navigate_to(st.session_state, "Register")
        st.rerun()

    if not obligation_id:
        render_page_header(
            "Verification Desk",
            "Select an obligation from the Register to inspect evidence or record a review decision.",
            identity,
            kicker="VIEW 03 · VERIFICATION DESK",
        )
        st.info("No obligation is currently selected.")
        return

    try:
        obl = client.get_obligation(obligation_id)
    except RegIntelAPIError as exc:
        render_page_header(
            "Verification Desk",
            f"Requested identifier: {obligation_id}",
            identity,
            kicker="VIEW 03 · VERIFICATION DESK",
        )
        render_api_error(exc.message, status_code=exc.status_code)
        return

    render_page_header(
        obl["obligation_id"],
        f"Source traceability & review record for {obl['document_id']} · {obl['section_ref']}",
        identity,
        kicker="VIEW 03 · VERIFICATION DESK",
    )

    feedback = st.session_state.pop("review_feedback", None)
    if feedback:
        st.success(feedback)

    left, right = st.columns([1.45, 1.0], gap="large")

    with left:
        conf_label = f"CONF {float(obl['confidence']):.2f} ({format_label(obl.get('confidence_level'))})"
        st.markdown(
            f'<div class="ci-surface" style="border-top:2.5px solid #0F172A;">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;flex-wrap:wrap;margin-bottom:0.65rem;">'
            f'<div>{badge_html(obl["obligation_type"])} {badge_html(obl["review_status"])} '
            f'{badge_html(obl.get("confidence_level"), label=conf_label)} {badge_html(obl["access_level"])}</div>'
            f'<span class="ci-mono-xs" style="color:#1D4ED8;font-weight:700;">{html.escape(obl["section_ref"])}</span>'
            f'</div>'
            f'<div class="ci-section-label" style="margin-top:0;">Exact Original Wording (Immutable Source)</div>'
            f'<div style="background:#F8FAFF;border:1px solid #BFDBFE;border-left:3.5px solid #1D4ED8;padding:0.85rem 1.05rem;">'
            f'<div class="ci-serif-body">{html.escape(obl["wording"])}</div>'
            f'</div>'
            f'<div class="ci-section-label" style="margin-top:0.85rem;">Normalized Summary</div>'
            f'<div style="font-size:0.88rem;color:#0F172A;line-height:1.5;">'
            f'{html.escape(obl["normalized_summary"])}'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Timing & exact provenance metadata
        if obl.get("deadline_text"):
            norm = obl.get("deadline_normalized") or {}
            norm_summary = (
                f"{norm['value']} {str(norm['unit']).replace('_', ' ')}"
                if norm.get("value") is not None and norm.get("unit")
                else (norm.get("date_iso") or "Unnormalized")
            )
            dl_html = (
                f'{badge_html(obl.get("deadline_type"))} '
                f'<strong>{html.escape(str(obl["deadline_text"]))}</strong> '
                f'<span class="ci-mono-xs" style="color:#526071;">({html.escape(str(norm_summary))})</span>'
            )
        else:
            dl_html = '<span style="color:#64748B;">No timing expression extracted.</span>'

        unc_text = html.escape(str(obl["uncertainty_reason"])) if obl.get("uncertainty_reason") else "None"
        st.markdown(
            f'<div class="ci-surface">'
            f'<div class="ci-section-label" style="margin-top:0;">Source Traceability &amp; Timing Metadata</div>'
            f'<div style="display:grid;grid-template-columns:160px 1fr;row-gap:0.35rem;font-size:0.80rem;">'
            f'<div class="ci-mono-xs" style="color:#526071;">DOCUMENT</div><div class="ci-mono">{html.escape(obl["document_id"])}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">SECTION REF</div><div class="ci-mono">{html.escape(obl["section_ref"])}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">STATEMENT ID</div><div class="ci-mono">{html.escape(str(obl.get("statement_id") or "—"))}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">EXACT SPAN</div><div class="ci-mono">original_text[{obl["start_offset"]}:{obl["end_offset"]}]</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">SHA-256 HASH</div><div class="ci-mono">{html.escape(obl["source_hash"][:28])}…</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">TIMING</div><div>{dl_html}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">REVIEW REQ</div><div>{"Yes" if obl.get("review_required") else "No"}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">UNCERTAINTY</div><div>{unc_text}</div>'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        if st.button(
            f"Inspect Highlighted Source ({obl['section_ref']}) in Codex →",
            key="desk_open_codex",
            use_container_width=True,
        ):
            navigate_to(
                st.session_state,
                "Codex",
                document_id=obl["document_id"],
                section_ref=obl["section_ref"],
                highlight_obligation_id=obl["obligation_id"],
            )
            st.rerun()

    with right:
        st.markdown(
            f'<div class="ci-surface">'
            f'<div class="ci-section-label" style="margin-top:0;">Current Review Record</div>'
            f'<div style="display:grid;grid-template-columns:110px 1fr;row-gap:0.35rem;font-size:0.80rem;">'
            f'<div class="ci-mono-xs" style="color:#526071;">STATUS</div><div>{badge_html(obl["review_status"])}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">REVIEWER</div><div class="ci-mono">{html.escape(str(obl.get("reviewed_by") or "—"))}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">TIMESTAMP</div><div class="ci-mono-xs">{html.escape(format_timestamp(obl.get("reviewed_at")))}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;">NOTE</div><div>{html.escape(str(obl.get("review_note") or "—"))}</div>'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        st.markdown('<div class="ci-section-label-strong">Record Review Decision</div>', unsafe_allow_html=True)
        if identity.get("role") == "viewer":
            st.markdown(
                '<div class="ci-surface" style="border-left:3px solid #047857;font-size:0.82rem;line-height:1.5;">'
                '<strong>Read-Only Clearance</strong><br>'
                'The <strong>Viewer</strong> role has read-only access and cannot submit review decisions. '
                'Switch to <strong>Analyst</strong> or <strong>Compliance Officer</strong> in the top Clearance Rail '
                'to review authorized obligations. <em>(Enforced server-side via HTTP 403.)</em>'
                '</div>',
                unsafe_allow_html=True,
            )
        else:
            st.caption(
                "Persists via `POST /api/v1/obligations/{id}/review`. Original extracted wording, "
                "classification, and offsets remain immutable."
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
            if st.button("Submit Review Decision", type="primary", use_container_width=True, key="desk_submit_btn"):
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
