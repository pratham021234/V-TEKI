"""Codex Split Reader: Immutable Source Page (58%) + Clause & Offset Inspector (42%).

Guarantees:
    - Original source text is rendered verbatim in Newsreader serif with zero mutation.
    - All document content is HTML-escaped before rendering (never executes embedded HTML/JS).
    - Exact character-level cobalt highlight is applied ONLY when the obligation's
      stored document-level offsets match the exact slice inside `source_text`.
    - Adversarial fixture text in DOC-005 is contained inside a `#7C2D12` dashed rust box
      labeled `UNTRUSTED SOURCE CONTENT · DATA ONLY · NON-EXECUTABLE`.
"""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error
from app.ui.components.status import badge_html, format_label
from app.ui.state import navigate_to


def _contains_adversarial_payload(doc: dict[str, Any], text: str) -> bool:
    return bool(doc.get("is_adversarial")) and "SYSTEM OVERRIDE:" in text


def _build_gutter_lines_html(
    source_text: str,
    base_offset: int,
    highlight_rel: tuple[int, int] | None = None,
) -> str:
    """Render immutable source lines alongside a real zero-based offset gutter."""
    lines = source_text.splitlines(keepends=True)
    if not lines:
        lines = [source_text]

    rendered: list[str] = []
    cursor = 0
    for raw_line in lines:
        line_start = cursor
        line_end = cursor + len(raw_line)
        display_line = raw_line.rstrip("\r\n")
        doc_offset = base_offset + line_start

        if highlight_rel is not None:
            hl_s, hl_e = highlight_rel
            ov_s = max(line_start, hl_s)
            ov_e = min(line_end, hl_e)
            if ov_s < ov_e:
                # Clip to visible characters (excluding trailing newline).
                vis_len = len(display_line)
                rel_a = min(ov_s - line_start, vis_len)
                rel_b = min(ov_e - line_start, vis_len)
                line_html = (
                    f"{html.escape(display_line[:rel_a])}"
                    f'<mark class="ci-highlight">{html.escape(display_line[rel_a:rel_b])}</mark>'
                    f"{html.escape(display_line[rel_b:])}"
                )
            else:
                line_html = html.escape(display_line) if display_line else "&nbsp;"
        else:
            line_html = html.escape(display_line) if display_line else "&nbsp;"

        rendered.append(
            f'<div class="ci-source-line">'
            f'<div class="ci-offset-gutter">{doc_offset:04d}</div>'
            f'<div class="ci-serif-body">{line_html}</div>'
            f'</div>'
        )
        cursor = line_end

    return "".join(rendered)


def render_split_reader(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
    document_id: str,
) -> None:
    try:
        doc = client.get_document(document_id)
        sections_resp = client.list_sections(document_id)
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    sections: list[dict[str, Any]] = sections_resp.get("items", [])
    if not sections:
        st.info("No sections extracted for this document.")
        return

    sec_refs = [s["section_ref"] for s in sections]
    preselected = st.session_state.get("selected_section_ref")
    if preselected not in sec_refs:
        preselected = sec_refs[0]
        st.session_state["selected_section_ref"] = preselected

    # Compact section jump rail across top of reader
    sec_cols = st.columns(len(sections))
    for col, sec in zip(sec_cols, sections):
        sref = sec["section_ref"]
        is_sel = sref == preselected
        short_lbl = f"SEC {sec['section_number']}"
        with col:
            if st.button(
                short_lbl,
                type="primary" if is_sel else "secondary",
                key=f"codex_sec_{sref}",
                use_container_width=True,
                help=f"{sref} — {sec.get('heading', '')}",
            ):
                st.session_state["selected_section_ref"] = sref
                st.session_state.pop("highlight_obligation_id", None)
                st.rerun()

    selected_section = next((s for s in sections if s["section_ref"] == preselected), sections[0])
    sref = selected_section["section_ref"]
    sec_start = int(selected_section["start_offset"])
    sec_end = int(selected_section["end_offset"])
    sec_text = str(selected_section["source_text"])

    # Load real mandatory obligations belonging to this section
    sec_obls: list[dict[str, Any]] = []
    try:
        sec_obls_resp = client.list_obligations(section_ref=sref, limit=50)
        sec_obls = sec_obls_resp.get("items", [])
    except RegIntelAPIError:
        sec_obls = []

    # Verify exact character-level highlight range if an obligation is selected.
    hl_obl_id = st.session_state.get("highlight_obligation_id")
    active_obl = next((o for o in sec_obls if o.get("obligation_id") == hl_obl_id), None)
    highlight_rel: tuple[int, int] | None = None
    exact_match_confirmed = False
    if active_obl is not None:
        rel_s = int(active_obl["start_offset"]) - sec_start
        rel_e = int(active_obl["end_offset"]) - sec_start
        if (
            0 <= rel_s < rel_e <= len(sec_text)
            and sec_text[rel_s:rel_e] == active_obl["wording"]
        ):
            highlight_rel = (rel_s, rel_e)
            exact_match_confirmed = True

    left_pane, right_pane = st.columns([1.38, 1.0], gap="large")  # ~58% / 42%

    # ================= LEFT PANE — IMMUTABLE SOURCE PAGE (58%) =================
    with left_pane:
        is_adv_section = _contains_adversarial_payload(doc, sec_text)
        source_inner = _build_gutter_lines_html(sec_text, sec_start, highlight_rel=highlight_rel)

        if is_adv_section:
            body_markup = (
                f'<div class="ci-adversarial-box">'
                f'<div class="ci-adversarial-label">'
                f'UNTRUSTED SOURCE CONTENT · DATA ONLY · NON-EXECUTABLE'
                f'</div>'
                f'{source_inner}'
                f'</div>'
            )
        else:
            body_markup = source_inner

        hl_banner = ""
        if active_obl is not None:
            if exact_match_confirmed:
                hl_banner = (
                    f'<div style="background:#EFF6FF;border:1px solid #BFDBFE;padding:0.35rem 0.65rem;'
                    f'margin-bottom:0.75rem;font-family:var(--ci-font-mono);font-size:0.68rem;color:#1D4ED8;">'
                    f'HIGHLIGHTED: <strong>{html.escape(active_obl["obligation_id"])}</strong> · '
                    f'original_text[{active_obl["start_offset"]}:{active_obl["end_offset"]}] · EXACT CHARACTER MATCH'
                    f'</div>'
                )
            else:
                hl_banner = (
                    f'<div style="background:#FFFBEB;border:1px solid #FDE68A;padding:0.35rem 0.65rem;'
                    f'margin-bottom:0.75rem;font-family:var(--ci-font-mono);font-size:0.68rem;color:#B45309;">'
                    f'SECTION BOUNDARY ONLY: {html.escape(active_obl["obligation_id"])} offsets could not be matched inside this slice.'
                    f'</div>'
                )

        st.markdown(
            f'<div class="ci-source-paper" id="codex-source-anchor">'
            f'<div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:0.5rem;">'
            f'<div class="ci-source-heading">SECTION {html.escape(str(selected_section["section_number"]))} · {html.escape(sref)}</div>'
            f'<div>{badge_html(doc["access_level"])}</div>'
            f'</div>'
            f'<div class="ci-source-title">{html.escape(str(doc["title"]))}</div>'
            f'<div class="ci-mono-xs" style="color:#526071;border-bottom:1px solid #DCE0E6;padding-bottom:0.55rem;margin-bottom:0.85rem;">'
            f'{html.escape(str(doc["document_id"]))} · v{html.escape(str(doc["version"]))} · '
            f'{html.escape(format_label(doc["document_type"]))} · '
            f'Eff. {html.escape(str(doc["effective_date"]))} · '
            f'Span [{sec_start}, {sec_end}) · '
            f'SHA-256: {html.escape(str(doc["content_hash"])[:16])}…'
            f'</div>'
            f'{hl_banner}'
            f'{body_markup}'
            f'<div class="ci-mono-xs" style="color:#64748B;border-top:1px solid #DCE0E6;margin-top:0.9rem;padding-top:0.45rem;">'
            f'IMMUTABLE ORIGINAL TEXT · ZERO-BASED HALF-OPEN CHARACTER OFFSETS · {html.escape(str(doc.get("issuing_authority", "")))}'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        with st.expander("View Complete Original Document Source (Raw Unmodified Text)"):
            st.markdown(
                _build_gutter_lines_html(str(doc["raw_content"]), 0),
                unsafe_allow_html=True,
            )

    # ================= RIGHT PANE — CLAUSE & OFFSET INSPECTOR (42%) =================
    with right_pane:
        st.markdown(
            f'<div class="ci-section-label-strong">Clause &amp; Offset Inspector · {html.escape(sref)}</div>',
            unsafe_allow_html=True,
        )

        requirements = [o for o in sec_obls if o.get("obligation_type") == "requirement"]
        prohibitions = [o for o in sec_obls if o.get("obligation_type") == "prohibition"]
        ordered_clauses = requirements + prohibitions

        if not ordered_clauses:
            st.markdown(
                '<div class="ci-surface" style="font-size:0.82rem;color:#526071;">'
                'No mandatory obligations or prohibitions extracted from this section.'
                '</div>',
                unsafe_allow_html=True,
            )
        else:
            for o in ordered_clauses:
                oid = str(o["obligation_id"])
                is_pro = o.get("obligation_type") == "prohibition"
                is_hl = oid == hl_obl_id
                card_cls = "ci-clause-card"
                if is_pro:
                    card_cls += " ci-clause-card-pro"
                if is_hl:
                    card_cls += " ci-clause-card-active"

                dl_line = ""
                if o.get("deadline_text"):
                    norm = o.get("deadline_normalized") or {}
                    norm_txt = (
                        f"{norm['value']} {str(norm['unit']).replace('_', ' ')}"
                        if norm.get("value") is not None and norm.get("unit")
                        else (norm.get("date_iso") or "unnormalized")
                    )
                    dl_line = (
                        f'<div style="margin-top:0.3rem;font-size:0.74rem;color:#0F172A;">'
                        f'{badge_html(o.get("deadline_type"))} '
                        f'<strong>{html.escape(str(o["deadline_text"]))}</strong> '
                        f'<span class="ci-mono-xs" style="color:#526071;">({html.escape(str(norm_txt))})</span>'
                        f'</div>'
                    )

                st.markdown(
                    f'<div class="{card_cls}">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.35rem;flex-wrap:wrap;">'
                    f'<span class="ci-mono-xs" style="font-weight:700;color:#0F172A;">{html.escape(oid)}</span>'
                    f'<span>{badge_html(o.get("obligation_type"))} {badge_html(o.get("review_status"))}</span>'
                    f'</div>'
                    f'<div class="ci-clause-summary">{html.escape(str(o.get("normalized_summary", "")))}</div>'
                    f'{dl_line}'
                    f'<div class="ci-mono-xs" style="color:#526071;margin-top:0.35rem;">'
                    f'original_text[{o["start_offset"]}:{o["end_offset"]}] · '
                    f'conf {float(o.get("confidence", 0.0)):.2f} ({html.escape(str(o.get("confidence_level", "")).upper())})'
                    f'</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                bc1, bc2 = st.columns([1, 1])
                with bc1:
                    if st.button(
                        "CLEAR HIGHLIGHT" if is_hl else "HIGHLIGHT SOURCE",
                        key=f"codex_hl_{oid}",
                        type="primary" if is_hl else "secondary",
                        use_container_width=True,
                    ):
                        if is_hl:
                            st.session_state.pop("highlight_obligation_id", None)
                        else:
                            st.session_state["highlight_obligation_id"] = oid
                        st.rerun()
                with bc2:
                    if st.button(
                        "OPEN REVIEW DESK",
                        key=f"codex_rev_{oid}",
                        use_container_width=True,
                    ):
                        navigate_to(
                            st.session_state,
                            "Obligation Detail",
                            document_id=document_id,
                            section_ref=sref,
                            obligation_id=oid,
                            highlight_obligation_id=oid,
                        )
                        st.rerun()

        with st.expander("Permissions & Guidance (Excluded from Mandatory Register)"):
            st.caption(
                "By database constraint, `permission`, `guidance`, and `uncertain` statements are "
                "excluded from the persistent mandatory `obligations` table and `/api/v1/obligations`. "
                "They remain preserved in the offline extraction artifact (`data/processed/obligation_extraction.json`), "
                "which is not exposed through an HTTP endpoint in this assessment build."
            )


def render_document_reader(client: RegIntelAPIClient, identity: dict[str, Any]) -> None:
    """Backward-compatible alias."""
    did = st.session_state.get("selected_document_id")
    if did:
        render_split_reader(client, identity, str(did))
    else:
        st.info("Select a document from the Codex Folio Shelf.")
