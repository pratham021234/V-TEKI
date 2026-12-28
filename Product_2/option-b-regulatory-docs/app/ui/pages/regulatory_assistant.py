"""Signature Grounded Q&A Regulatory Assistant workspace."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.citations import render_citation_card
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html
from app.ui.components.tables import format_timestamp

SUGGESTED_QUESTIONS: tuple[str, ...] = (
    "What is the incident reporting deadline?",
    "How long must transaction records be retained?",
    "Which internal policy governs system access?",
    "What does the available policy say about access reviews?",
    "What is the exact penalty for missing the reporting deadline?",
)


def render_regulatory_assistant(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    render_page_header(
        "Regulatory Assistant",
        "Deterministic, citation-grounded Q&A restricted strictly to documents authorized for your role.",
        identity,
        show_demo_notice=True,
    )

    st.markdown('<div class="ri-section-heading">Suggested Grounded Questions</div>', unsafe_allow_html=True)
    btn_cols = st.columns(len(SUGGESTED_QUESTIONS))
    for idx, (col, prompt_text) in enumerate(zip(btn_cols, SUGGESTED_QUESTIONS)):
        short_label = [
            "Reporting deadline",
            "Record retention",
            "Access policy",
            "Access reviews",
            "Penalty (unsupported)",
        ][idx]
        with col:
            if st.button(short_label, key=f"sugg_{idx}", use_container_width=True):
                st.session_state["qa_draft_question"] = prompt_text
                st.rerun()

    if "qa_draft_question" not in st.session_state:
        st.session_state["qa_draft_question"] = ""

    with st.form("qa_submit_form", clear_on_submit=False):
        question_text = st.text_area(
            "Ask a question about authorized regulatory or policy documents",
            placeholder="e.g., What is the incident reporting deadline?",
            height=90,
            max_chars=500,
            key="qa_draft_question",
        )
        submitted = st.form_submit_button("Submit Question", type="primary")

    if submitted:
        cleaned = question_text.strip()
        if len(cleaned) < 3:
            st.warning("Enter a question with at least 3 characters.")
        else:
            with st.spinner("Retrieving authorized evidence and validating citations…"):
                try:
                    resp = client.ask_question(cleaned)
                    st.session_state["last_qa_response"] = resp
                    st.session_state["last_qa_question"] = cleaned
                except RegIntelAPIError as exc:
                    render_api_error(exc.message, status_code=exc.status_code)

    latest: dict[str, Any] | None = st.session_state.get("last_qa_response")
    if latest:
        status_val = latest.get("status", "insufficient_evidence")
        confidence_val = latest.get("confidence", "low")
        citations = latest.get("citations", [])
        box_class = "ri-answer-ok" if status_val == "answered" else "ri-answer-insufficient"

        st.markdown(
            f'<div class="{box_class}">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.45rem;">'
            f'<div>{badge_html(status_val)} {badge_html(confidence_val, label=f"Confidence: {confidence_val.upper()}")} '
            f'<span class="ri-badge ri-badge-neutral">{len(citations)} Citation(s)</span></div>'
            f'<div style="font-size:0.72rem;color:#64748B;">Generator: <code>{html.escape(str(latest.get("generator_name", "")))}</code></div>'
            f'</div>'
            f'<div style="font-size:0.78rem;color:#475569;margin-bottom:0.3rem;">'
            f'<strong>Question:</strong> {html.escape(str(latest.get("question", "")))}</div>'
            f'<div style="font-size:0.93rem;color:#0F172A;line-height:1.55;">'
            f'{html.escape(str(latest.get("answer", "")))}</div>'
            f'<div style="font-size:0.72rem;color:#64748B;margin-top:0.5rem;">'
            f'{html.escape(str(latest.get("confidence_disclaimer", "")))}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        if status_val == "answered" and citations:
            st.markdown("#### Supporting Citations")
            for idx, cit in enumerate(citations):
                render_citation_card(cit, key_prefix="qa_latest", index=idx)
        elif status_val == "insufficient_evidence":
            unsupported = latest.get("unsupported_aspects", [])
            if unsupported:
                st.caption("Unsupported aspects: " + ", ".join(unsupported))
            st.info(
                "No citations are shown because the documents authorized for your current "
                "identity do not provide sufficient supporting evidence."
            )

    # Accessible question history (from live backend)
    st.markdown('<div class="ri-section-heading">Authorized Question History</div>', unsafe_allow_html=True)
    try:
        hist_resp = client.list_question_history(limit=15, offset=0)
        hist_items = hist_resp.get("items", [])
        if not hist_items:
            st.caption("No prior questions recorded for this identity.")
        else:
            for item in hist_items:
                h_l, h_r = st.columns([4.6, 1.1])
                with h_l:
                    st.markdown(
                        f"{badge_html(item['status'])} "
                        f"<strong>{html.escape(item['question'])}</strong><br>"
                        f"<span style='font-size:0.74rem;color:#64748B;'>"
                        f"<code>{html.escape(item['question_id'])}</code> · "
                        f"{len(item.get('citations', []))} citation(s) · "
                        f"{html.escape(format_timestamp(item.get('created_at')))}"
                        f"</span>",
                        unsafe_allow_html=True,
                    )
                with h_r:
                    if st.button("View", key=f"hist_{item['question_id']}", use_container_width=True):
                        st.session_state["last_qa_response"] = item
                        st.session_state["qa_draft_question"] = item["question"]
                        st.rerun()
                st.markdown("<hr style='margin:0.4rem 0;border-color:#E2E8F0;'/>", unsafe_allow_html=True)
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
