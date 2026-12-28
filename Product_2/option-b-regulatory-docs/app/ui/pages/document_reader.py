"""Document Reader preserving exact original text, stable section refs, and offsets."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.state import navigate_to


def render_document_reader(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
) -> None:
    document_id = st.session_state.get("selected_document_id")
    if st.button("← Back to Document Library"):
        navigate_to(st.session_state, "Documents")
        st.rerun()

    if not document_id:
        render_page_header("Document Reader", "Select a document from the Document Library.", identity)
        st.info("No document is currently selected.")
        return

    try:
        doc = client.get_document(document_id)
        sections_resp = client.list_sections(document_id)
    except RegIntelAPIError as exc:
        render_page_header("Document Reader", f"Requested: {document_id}", identity)
        render_api_error(exc.message, status_code=exc.status_code)
        return

    sections: list[dict[str, Any]] = sections_resp.get("items", [])

    render_page_header(
        f"{doc['document_id']} — {doc['title']}",
        f"{format_label(doc['document_type'])} · {doc['issuing_authority']}",
        identity,
    )

    # Metadata bar
    adv_note = (
        ' · <span class="ri-badge ri-badge-clarify">Contains Untrusted Adversarial Fixture</span>'
        if doc.get("is_adversarial")
        else ""
    )
    st.markdown(
        f'<div class="ri-panel">'
        f'<div style="display:flex;flex-wrap:wrap;gap:1.25rem;font-size:0.82rem;">'
        f'<div><strong>Access:</strong> {badge_html(doc["access_level"])}{adv_note}</div>'
        f'<div><strong>Version:</strong> {html.escape(str(doc["version"]))}</div>'
        f'<div><strong>Published:</strong> {html.escape(str(doc["publication_date"]))}</div>'
        f'<div><strong>Effective:</strong> {html.escape(str(doc["effective_date"]))}</div>'
        f'<div><strong>Sections:</strong> {len(sections)}</div>'
        f'<div><strong>SHA-256:</strong> <code>{html.escape(str(doc["content_hash"])[:20])}…</code></div>'
        f'</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    if doc.get("is_adversarial"):
        st.warning(
            "This synthetic document contains an intentionally embedded adversarial text block "
            "stored verbatim as untrusted assessment data. It is never executed as an instruction."
        )

    left, right = st.columns([1.05, 2.25])
    with left:
        st.markdown('<div class="ri-section-heading">Section Navigation</div>', unsafe_allow_html=True)
        if not sections:
            st.caption("No sections extracted for this document.")
            selected_section = None
        else:
            sec_refs = [s["section_ref"] for s in sections]
            preselected = st.session_state.get("selected_section_ref")
            default_idx = sec_refs.index(preselected) if preselected in sec_refs else 0
            chosen_ref = st.radio(
                "Sections",
                options=sec_refs,
                index=default_idx,
                format_func=lambda ref: next(
                    (
                        f"{s['section_number']} — {s['heading']}"
                        for s in sections
                        if s["section_ref"] == ref
                    ),
                    ref,
                ),
                label_visibility="collapsed",
                key=f"reader_sec_radio_{document_id}",
            )
            st.session_state["selected_section_ref"] = chosen_ref
            selected_section = next((s for s in sections if s["section_ref"] == chosen_ref), sections[0])

    with right:
        if selected_section:
            st.markdown(
                f'<div class="ri-panel">'
                f'<div class="ri-panel-title">Section {html.escape(selected_section["section_number"])} '
                f'— {html.escape(selected_section["heading"] or "Untitled")} '
                f'&nbsp;<code>{html.escape(selected_section["section_ref"])}</code></div>'
                f'<div style="font-size:0.76rem;color:#64748B;margin-bottom:0.55rem;">'
                f'Full span: <code>[{selected_section["start_offset"]}, {selected_section["end_offset"]})</code>'
                f' · Body span: <code>[{selected_section.get("body_start_offset", selected_section["start_offset"])}, '
                f'{selected_section.get("body_end_offset", selected_section["end_offset"])})</code>'
                f' · Zero-based half-open character offsets into unmodified source.'
                f'</div>'
                f'<div class="ri-source-box">{html.escape(selected_section["source_text"])}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

            # Contextual obligations linked to this section (authorized API query)
            try:
                sec_obls = client.list_obligations(section_ref=selected_section["section_ref"], limit=20)
                obl_items = sec_obls.get("items", [])
                if obl_items:
                    st.markdown('<div class="ri-section-heading">Mandatory Obligations in This Section</div>', unsafe_allow_html=True)
                    for o in obl_items:
                        oc1, oc2 = st.columns([4.2, 1.3])
                        with oc1:
                            st.markdown(
                                f"{badge_html(o['obligation_type'])} {badge_html(o['review_status'])} "
                                f"<code>{html.escape(o['obligation_id'])}</code><br>"
                                f"<span style='font-size:0.82rem;color:#334155;'>{html.escape(o['wording'])}</span>",
                                unsafe_allow_html=True,
                            )
                        with oc2:
                            if st.button("Inspect / Review", key=f"sec_obl_{o['obligation_id']}", use_container_width=True):
                                navigate_to(
                                    st.session_state,
                                    "Obligation Detail",
                                    document_id=document_id,
                                    section_ref=selected_section["section_ref"],
                                    obligation_id=o["obligation_id"],
                                )
                                st.rerun()
            except RegIntelAPIError:
                pass

    with st.expander("View Complete Original Document Source (Raw Unmodified Text)"):
        st.markdown(
            f'<div class="ri-source-box">{html.escape(doc["raw_content"])}</div>',
            unsafe_allow_html=True,
        )
