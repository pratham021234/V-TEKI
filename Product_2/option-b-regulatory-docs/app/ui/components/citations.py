"""Exact-quote verified citation card component with Reader navigation."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.state import navigate_to


def render_citation_card(
    citation: dict[str, Any],
    *,
    key_prefix: str = "cit",
    index: int = 0,
) -> None:
    doc_id = str(citation.get("document_id", ""))
    doc_title = str(citation.get("document_title", doc_id))
    section_ref = str(citation.get("section_ref", ""))
    start = citation.get("start_offset", 0)
    end = citation.get("end_offset", 0)
    quoted = str(citation.get("quoted_text", ""))
    src_hash = str(citation.get("document_content_hash", ""))
    integrity_ok = bool(citation.get("source_integrity_verified", False))
    support_ok = bool(citation.get("supports_answer_verified", False))

    status_bits: list[str] = []
    if integrity_ok:
        status_bits.append('<span class="ri-badge ri-badge-approved">Source Verified</span>')
    if support_ok:
        status_bits.append('<span class="ri-badge ri-badge-high">Support Verified</span>')

    st.markdown(
        f'<div class="ri-citation">'
        f'<div class="ri-citation-meta">'
        f'<span><strong>{html.escape(doc_id)}</strong> · {html.escape(doc_title)} · '
        f'<code>{html.escape(section_ref)}</code></span>'
        f'<span>{" ".join(status_bits)}</span>'
        f'</div>'
        f'<div class="ri-citation-quote">{html.escape(quoted)}</div>'
        f'<div style="font-size:0.72rem;color:#64748B;margin-top:4px;">'
        f'Offsets: <code>[{html.escape(str(start))}, {html.escape(str(end))})</code> · '
        f'SHA-256: <code>{html.escape(src_hash[:16])}…</code>'
        f'</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    if doc_id and section_ref:
        if st.button(
            f"Open {section_ref} in Document Reader",
            key=f"{key_prefix}_open_{index}_{section_ref}",
        ):
            navigate_to(
                st.session_state,
                "Document Reader",
                document_id=doc_id,
                section_ref=section_ref,
            )
            st.rerun()
