"""View 4 — Grounded Research Brief (Chancery & Ink Regulatory Assistant).

Designed as a legal research brief — zero chat bubbles, zero avatars, zero fake
typing indicators, and strictly truthful API telemetry only.
"""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.citations import render_citation_card
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.components.tables import format_timestamp
from app.ui.state import navigate_to

SUGGESTED_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("Reporting deadline", "What is the incident reporting deadline?"),
    ("Record retention", "How long must transaction records be retained?"),
    ("Access policy", "Which internal policy governs system access?"),
    ("Access reviews", "What does the available policy say about access reviews?"),
    ("Penalty (unsupported)", "What is the exact penalty for missing the reporting deadline?"),
)


def render_regulatory_assistant(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    render_page_header(
        "Grounded Research Brief",
        "Deterministic, citation-validated inquiry strictly bounded by your active authorization scope.",
        identity,
        kicker="VIEW 04 · REGULATORY ASSISTANT",
        show_demo_notice=True,
    )

    # Dynamic active security boundary (real API count)
    doc_total = 0
    try:
        docs_meta = client.list_documents(limit=1, offset=0)
        doc_total = int(docs_meta.get("total", 0))
    except RegIntelAPIError:
        doc_total = 0

    role_upper = format_label(identity.get("role")).upper()
    scope_upper = ", ".join(lvl.upper() for lvl in identity.get("allowed_access_levels", []))

    st.markdown(
        f'<div class="ci-mono-xs" style="color:#1D4ED8;font-weight:600;margin-bottom:0.38rem;">'
        f'AS {html.escape(role_upper)} · SEARCHING {doc_total} AUTHORIZED DOCUMENT(S) ({html.escape(scope_upper)})'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Suggested grounded inquiries
    s_cols = st.columns(len(SUGGESTED_QUESTIONS))
    for idx, (col, (short_lbl, prompt_text)) in enumerate(zip(s_cols, SUGGESTED_QUESTIONS)):
        with col:
            if st.button(short_lbl, key=f"sugg_{idx}", use_container_width=True):
                st.session_state["qa_draft_question"] = prompt_text
                st.rerun()

    if "qa_draft_question" not in st.session_state:
        st.session_state["qa_draft_question"] = ""

    with st.form("qa_submit_form", clear_on_submit=False):
        question_text = st.text_area(
            "Research inquiry",
            placeholder="Ask a question about your authorized regulatory documents...",
            height=86,
            max_chars=500,
            label_visibility="collapsed",
            key="qa_draft_question",
        )
        sub_l, sub_r = st.columns([4.2, 1.3])
        with sub_l:
            st.caption("No external LLM is used. Answers derive strictly from verified authorized source passages.")
        with sub_r:
            submitted = st.form_submit_button("Execute Inquiry", type="primary", use_container_width=True)

    if submitted:
        cleaned = question_text.strip()
        if len(cleaned) < 3:
            st.warning("Enter an inquiry with at least 3 characters.")
        else:
            with st.spinner("Retrieving authorized evidence and validating citations..."):
                try:
                    resp = client.ask_question(cleaned)
                    st.session_state["last_qa_response"] = resp
                    st.session_state["last_qa_question"] = cleaned
                except RegIntelAPIError as exc:
                    render_api_error(exc.message, status_code=exc.status_code)

    latest: dict[str, Any] | None = st.session_state.get("last_qa_response")
    if latest:
        status_val = str(latest.get("status", "insufficient_evidence"))
        conf_val = str(latest.get("confidence", "low"))
        citations: list[dict[str, Any]] = latest.get("citations", [])
        gen_name = str(latest.get("generator_name", ""))
        allowed_resp = ", ".join(lvl.upper() for lvl in latest.get("allowed_access_levels", []))

        # Truthful telemetry strip derived strictly from the returned AnswerResponse
        verified_src_count = sum(1 for c in citations if c.get("source_integrity_verified"))
        verified_sup_count = sum(1 for c in citations if c.get("supports_answer_verified"))
        cit_telemetry = (
            f"{verified_src_count}/{len(citations)} SRC · {verified_sup_count}/{len(citations)} SUP"
            if citations
            else "0 CITATIONS"
        )
        st.markdown(
            f'<div class="ci-telemetry">'
            f'<div class="ci-tel-step">01 ROLE: <strong>{html.escape(role_upper)}</strong></div>'
            f'<div class="ci-tel-step">02 SCOPE: <strong>{html.escape(allowed_resp or scope_upper)}</strong></div>'
            f'<div class="ci-tel-step">03 GENERATOR: <strong>{html.escape(gen_name)}</strong></div>'
            f'<div class="ci-tel-step">04 CITATIONS: <strong>{html.escape(cit_telemetry)}</strong></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        if status_val == "answered":
            ans_col, proof_col = st.columns([1.5, 1.0], gap="large")  # 60% / 40%
            with ans_col:
                chips_html = " ".join(
                    f'<span class="ci-cite-chip">[{html.escape(str(c.get("section_ref", "")))}]</span>'
                    for c in citations
                )
                st.markdown(
                    f'<div class="ci-brief-answer">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">'
                    f'<div>{badge_html("answered")} {badge_html(conf_val, label=f"CONFIDENCE: {conf_val.upper()}")} '
                    f'<span class="ri-badge ri-badge-neutral">{len(citations)} CITATION(S)</span></div>'
                    f'<span class="ci-mono-xs" style="color:#526071;">{html.escape(str(latest.get("question_id", "")))}</span>'
                    f'</div>'
                    f'<div class="ci-mono-xs" style="color:#526071;margin-top:0.55rem;">INQUIRY</div>'
                    f'<div style="font-size:0.86rem;font-weight:600;color:#0F172A;margin-top:0.1rem;">'
                    f'{html.escape(str(latest.get("question", "")))}'
                    f'</div>'
                    f'<div class="ci-brief-prose">{html.escape(str(latest.get("answer", "")))}</div>'
                    f'<div style="margin-top:0.4rem;">{chips_html}</div>'
                    f'<div style="font-size:0.72rem;color:#526071;border-top:1px solid #DCE0E6;margin-top:0.75rem;padding-top:0.45rem;">'
                    f'{html.escape(str(latest.get("confidence_disclaimer", "")))}'
                    f'</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                # Compact interactive reference jump row
                if citations:
                    st.markdown('<div class="ci-section-label">Jump to Cited Source</div>', unsafe_allow_html=True)
                    jcols = st.columns(min(len(citations), 3))
                    for idx, cit in enumerate(citations):
                        with jcols[idx % len(jcols)]:
                            sref = str(cit.get("section_ref", ""))
                            if st.button(f"Open [{sref}]", key=f"ans_jump_{idx}_{sref}", use_container_width=True):
                                navigate_to(
                                    st.session_state,
                                    "Codex",
                                    document_id=str(cit.get("document_id", "")),
                                    section_ref=sref,
                                )
                                st.rerun()

            with proof_col:
                st.markdown('<div class="ci-section-label-strong" style="margin-top:0;">Citation Proof Rail</div>', unsafe_allow_html=True)
                for idx, cit in enumerate(citations):
                    render_citation_card(cit, key_prefix="qa_latest", index=idx)
        else:
            unsupported = latest.get("unsupported_aspects", [])
            unsup_line = (
                f'<div class="ci-mono-xs" style="color:#526071;margin-top:0.55rem;">'
                f'UNSUPPORTED ASPECTS: {html.escape(", ".join(str(x) for x in unsupported))}'
                f'</div>'
                if unsupported
                else ""
            )
            st.markdown(
                f'<div class="ci-insufficient-panel">'
                f'<div class="ci-insufficient-head">'
                f'<span>STATUS: INSUFFICIENT EVIDENCE</span>'
                f'<span>{len(citations)} CITATIONS</span>'
                f'</div>'
                f'<div class="ci-mono-xs" style="color:#526071;margin-bottom:0.3rem;">'
                f'INQUIRY: {html.escape(str(latest.get("question", "")))}'
                f'</div>'
                f'<p class="ci-insufficient-body">'
                f'The authorized documents available to your role do not contain sufficient evidence '
                f'to answer this question. No unsupported claim has been inferred.'
                f'</p>'
                f'{unsup_line}'
                f'<div style="font-size:0.72rem;color:#526071;border-top:1px solid #FDE68A;margin-top:0.65rem;padding-top:0.4rem;">'
                f'Backend response: {html.escape(str(latest.get("answer", "")))}'
                f'</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

    # Scoped authorized question history
    st.markdown('<div class="ci-section-label-strong">Authorized Inquiry History</div>', unsafe_allow_html=True)
    try:
        hist_resp = client.list_question_history(limit=15, offset=0)
        hist_items = hist_resp.get("items", [])
        if not hist_items:
            st.caption("No prior inquiries recorded for this identity.")
        else:
            for item in hist_items:
                hl, hr = st.columns([4.7, 1.1])
                with hl:
                    st.markdown(
                        f'{badge_html(item["status"])} '
                        f'<strong style="font-size:0.84rem;color:#0F172A;">{html.escape(item["question"])}</strong><br>'
                        f'<span class="ci-mono-xs" style="color:#526071;">'
                        f'{html.escape(item["question_id"])} · {len(item.get("citations", []))} CITATION(S) · '
                        f'{html.escape(format_timestamp(item.get("created_at")))}'
                        f'</span>',
                        unsafe_allow_html=True,
                    )
                with hr:
                    if st.button("LOAD BRIEF", key=f"hist_{item['question_id']}", use_container_width=True):
                        st.session_state["last_qa_response"] = item
                        st.session_state["qa_draft_question"] = item["question"]
                        st.rerun()
                st.markdown("<hr style='margin:0.35rem 0 !important;border-color:#DCE0E6 !important;'/>", unsafe_allow_html=True)
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
