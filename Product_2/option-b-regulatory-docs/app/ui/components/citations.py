"""Chancery & Ink Citation Proof Rail card with exact serif quote and Codex jump link."""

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
        status_bits.append('<span class="ri-badge ri-badge-cobalt">Support Verified</span>')

    hash_html = (
        f' · SHA-256: <code>{html.escape(src_hash[:12])}…</code>'
        if src_hash
        else ""
    )

    st.markdown(
        f'<div class="ci-proof-card">'
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.5rem;flex-wrap:wrap;">'
        f'<div>'
        f'<div class="ci-mono-xs" style="color:#1D4ED8;font-weight:700;">{html.escape(section_ref)}</div>'
        f'<div style="font-size:0.78rem;font-weight:600;color:#0F172A;">{html.escape(doc_title)}</div>'
        f'</div>'
        f'<div style="display:flex;gap:0.25rem;flex-wrap:wrap;">{"".join(status_bits)}</div>'
        f'</div>'
        f'<div class="ci-proof-quote">{html.escape(quoted)}</div>'
        f'<div class="ci-mono-xs" style="color:#526071;">'
        f'original_text[{html.escape(str(start))}:{html.escape(str(end))}]{hash_html}'
        f'</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    if doc_id and section_ref:
        if st.button(
            f"Inspect {section_ref} in Codex →",
            key=f"{key_prefix}_open_{index}_{section_ref}",
            use_container_width=True,
        ):
            navigate_to(
                st.session_state,
                "Codex",
                document_id=doc_id,
                section_ref=section_ref,
            )
            st.rerun()
