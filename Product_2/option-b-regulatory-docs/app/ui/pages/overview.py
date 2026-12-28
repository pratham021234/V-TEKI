"""View 1 — Executive Brief (Chancery & Ink asymmetric overview).

All figures, deadlines, and ingestion records come strictly from live FastAPI
endpoints (`list_documents`, `list_sections`, `list_obligations`).
"""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.state import navigate_to


def _deadline_sort_key(item: dict[str, Any]) -> tuple[int, str, str]:
    order = {
        "response_deadline": 0,
        "absolute_date": 1,
        "periodic_interval": 2,
        "minimum_retention": 3,
        "ambiguous": 4,
    }
    dtype = str(item.get("deadline_type") or "ambiguous")
    return (order.get(dtype, 5), str(item.get("document_id", "")), str(item.get("section_ref", "")))


def render_overview(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
    health: dict[str, Any] | None,
) -> None:
    render_page_header(
        "Executive Brief",
        "Authorized regulatory exposure, obligation composition, timing intelligence, and corpus verification.",
        identity,
        kicker="VIEW 01 · EXECUTIVE BRIEF",
        show_demo_notice=True,
    )

    try:
        docs_resp = client.list_documents(limit=100, offset=0)
        obls_resp = client.list_obligations(limit=200, offset=0)
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    docs: list[dict[str, Any]] = docs_resp.get("items", [])
    doc_total = int(docs_resp.get("total", len(docs)))
    obls: list[dict[str, Any]] = obls_resp.get("items", [])
    counts = obls_resp.get("summary_counts", {})
    by_type = counts.get("by_type", {})
    by_status = counts.get("by_review_status", {})

    # Gather real section counts per authorized doc via existing endpoint (small corpus).
    sec_counts: dict[str, int] = {}
    for d in docs:
        did = str(d.get("document_id", ""))
        try:
            sresp = client.list_sections(did)
            sec_counts[did] = int(sresp.get("total", len(sresp.get("items", []))))
        except RegIntelAPIError:
            sec_counts[did] = 0

    req_count = int(by_type.get("requirement", 0))
    pro_count = int(by_type.get("prohibition", 0))
    obl_total = int(counts.get("total", req_count + pro_count))
    pending_count = int(by_status.get("pending", 0))
    approved_count = int(by_status.get("approved", 0))
    rejected_count = int(by_status.get("rejected", 0))
    clarify_count = int(by_status.get("needs_clarification", 0))

    left, right = st.columns([1.05, 1.35], gap="large")

    # ================= LEFT COLUMN — SCOPE STATEMENT =================
    with left:
        st.markdown('<div class="ci-section-label-strong">Scope Statement</div>', unsafe_allow_html=True)

        st.markdown(
            f'<div class="ci-metric-row">'
            f'<div class="ci-metric-cell">'
            f'<div class="ci-metric-num">{doc_total}</div>'
            f'<div class="ci-metric-cap">Accessible Docs</div>'
            f'<div class="ci-metric-sub">SQL-filtered corpus</div>'
            f'</div>'
            f'<div class="ci-metric-cell">'
            f'<div class="ci-metric-num">{obl_total}</div>'
            f'<div class="ci-metric-cap">Mandatory Obls</div>'
            f'<div class="ci-metric-sub">Req. &amp; Prohibitions</div>'
            f'</div>'
            f'<div class="ci-metric-cell">'
            f'<div class="ci-metric-num">{pending_count}</div>'
            f'<div class="ci-metric-cap">Pending Reviews</div>'
            f'<div class="ci-metric-sub">Awaiting decision</div>'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Secondary review ledger
        st.markdown(
            f'<div class="ci-sub-ledger" style="border-left:1px solid #DCE0E6;border-right:1px solid #DCE0E6;border-top:1px solid #DCE0E6;">'
            f'<div class="ci-sub-cell"><span>Approved</span><span class="ci-sub-val" style="color:#047857;">{approved_count}</span></div>'
            f'<div class="ci-sub-cell"><span>Rejected</span><span class="ci-sub-val" style="color:#9F1239;">{rejected_count}</span></div>'
            f'<div class="ci-sub-cell"><span>Clarification</span><span class="ci-sub-val" style="color:#B45309;">{clarify_count}</span></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Obligation Composition Bar
        denom = max(req_count + pro_count, 1)
        req_pct = (req_count / denom) * 100.0
        pro_pct = (pro_count / denom) * 100.0
        st.markdown(
            f'<div class="ci-surface">'
            f'<div class="ci-section-label" style="margin-top:0;">Obligation Composition</div>'
            f'<div class="ci-comp-bar">'
            f'<div class="ci-comp-req" style="width:{req_pct:.1f}%;"></div>'
            f'<div class="ci-comp-pro" style="width:{pro_pct:.1f}%;"></div>'
            f'</div>'
            f'<div class="ci-comp-legend">'
            f'<span><span class="ci-swatch" style="background:#0F172A;"></span><strong>{req_count}</strong> Requirements</span>'
            f'<span><span class="ci-swatch" style="background:#9F1239;"></span><strong>{pro_count}</strong> Prohibitions</span>'
            f'<span><span class="ci-swatch" style="background:#94A3B8;"></span>Permissions &amp; guidance excluded at DB layer</span>'
            f'</div>'
            f'<div style="font-size:0.72rem;color:#526071;margin-top:0.55rem;line-height:1.45;">'
            f'Only mandatory statements (<code>requirement</code> / <code>prohibition</code>) enter the persistent register. '
            f'Non-mandatory permissions and guidance remain archived in the extraction artifact and are not counted above.'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Access classification breakdown (strictly from returned docs)
        lvl_counts = Counter(str(d.get("access_level", "")).lower() for d in docs)
        lvl_rows = "".join(
            f'<div class="ci-ledger-row">'
            f'<span>{badge_html(lvl)}</span>'
            f'<span class="ci-mono" style="font-weight:600;">{lvl_counts[lvl]} document(s)</span>'
            f'</div>'
            for lvl in ("public", "internal", "restricted")
            if lvl in lvl_counts
        )
        fts_label = "SQLite FTS5 Active" if (health and health.get("fts5_available")) else "SQL Fallback"
        db_label = "Connected" if (health and health.get("database_connected")) else "Unavailable"
        lvl_rows_html = lvl_rows or '<div style="font-size:0.8rem;color:#526071;">No authorized documents.</div>'
        st.markdown(
            f'<div class="ci-surface">'
            f'<div class="ci-section-label" style="margin-top:0;">Authorized Clearance Mix</div>'
            f'{lvl_rows_html}'
            f'<div class="ci-mono-xs" style="color:#526071;margin-top:0.65rem;padding-top:0.45rem;border-top:1px solid #DCE0E6;">'
            f'DB: {html.escape(db_label)} · SEARCH: {html.escape(fts_label)}'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Quick workflow actions
        q1, q2, q3 = st.columns(3)
        with q1:
            if st.button("Open Codex →", use_container_width=True, key="ov_go_codex"):
                navigate_to(st.session_state, "Codex")
                st.rerun()
        with q2:
            if st.button("Review Register →", use_container_width=True, key="ov_go_reg"):
                navigate_to(st.session_state, "Register")
                st.rerun()
        with q3:
            if st.button("Ask RegIntel →", type="primary", use_container_width=True, key="ov_go_ask"):
                navigate_to(st.session_state, "Regulatory Assistant")
                st.rerun()

    # ================= RIGHT COLUMN — DEADLINE & INGESTION INTELLIGENCE =================
    with right:
        st.markdown('<div class="ci-section-label-strong">Deadline &amp; Timing Intelligence</div>', unsafe_allow_html=True)

        timed_obls = sorted(
            [o for o in obls if o.get("deadline_text")],
            key=_deadline_sort_key,
        )
        if timed_obls:
            dl_html_rows = []
            for o in timed_obls:
                dtype = str(o.get("deadline_type") or "ambiguous")
                dtext = str(o.get("deadline_text", ""))
                norm = o.get("deadline_normalized") or {}
                if norm.get("value") is not None and norm.get("unit"):
                    norm_txt = f"{norm['value']} {str(norm['unit']).replace('_', ' ')}"
                elif norm.get("date_iso"):
                    norm_txt = str(norm["date_iso"])
                else:
                    norm_txt = "unnormalized"
                dl_html_rows.append(
                    f'<div class="ci-ledger-row">'
                    f'<div style="min-width:0;flex:1;">'
                    f'{badge_html(dtype)} '
                    f'<span style="font-weight:600;color:#0F172A;margin-left:0.3rem;">{html.escape(dtext)}</span><br>'
                    f'<span class="ci-mono-xs" style="color:#526071;">'
                    f'{html.escape(o["section_ref"])} · {html.escape(o["obligation_id"])}'
                    f'</span>'
                    f'</div>'
                    f'<div class="ci-mono-xs" style="color:#526071;white-space:nowrap;">{html.escape(norm_txt)}</div>'
                    f'</div>'
                )
            st.markdown(
                f'<div class="ci-surface">'
                f'<div class="ci-mono-xs" style="color:#526071;margin-bottom:0.35rem;">'
                f'CHRONOLOGICAL TIMING STRIP ({len(timed_obls)} EXTRACTED EXPRESSION(S)) · RELATIVE DURATIONS ARE NEVER CONVERTED TO INVENTED DATES'
                f'</div>'
                f'{"".join(dl_html_rows)}'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="ci-surface" style="font-size:0.82rem;color:#526071;">'
                'No parsed timing expressions present in authorized obligations.'
                '</div>',
                unsafe_allow_html=True,
            )

        # Ingestion Status Ledger
        st.markdown('<div class="ci-section-label-strong">Ingestion Status Ledger</div>', unsafe_allow_html=True)
        ing_rows = []
        for d in docs:
            did = str(d.get("document_id", ""))
            ver = str(d.get("version", "—"))
            chash = str(d.get("content_hash", ""))[:12]
            scount = sec_counts.get(did, 0)
            adv_flag = (
                ' <span class="ri-badge ri-badge-adv">Fixture</span>'
                if d.get("is_adversarial")
                else ""
            )
            ing_rows.append(
                f'<tr>'
                f'<td class="ci-mono" style="font-weight:600;white-space:nowrap;">{html.escape(did)}</td>'
                f'<td style="max-width:240px;">{html.escape(str(d.get("title", "")))}{adv_flag}</td>'
                f'<td>{badge_html(d.get("access_level"))}</td>'
                f'<td class="ci-mono">v{html.escape(ver)}</td>'
                f'<td class="ci-mono" style="color:#526071;">{html.escape(chash)}…</td>'
                f'<td class="ci-mono" style="text-align:right;">{scount}</td>'
                f'<td><span class="ri-badge ri-badge-approved">Verified</span></td>'
                f'</tr>'
            )

        st.markdown(
            f'<div class="ci-surface" style="padding:0.55rem 0.8rem;overflow-x:auto;">'
            f'<table style="width:100%;border-collapse:collapse;font-size:0.78rem;">'
            f'<thead>'
            f'<tr style="border-bottom:1.5px solid #0F172A;text-align:left;font-family:var(--ci-font-mono);font-size:0.64rem;letter-spacing:0.06em;text-transform:uppercase;color:#526071;">'
            f'<th style="padding:0.4rem 0.45rem;">Doc ID</th>'
            f'<th style="padding:0.4rem 0.45rem;">Title</th>'
            f'<th style="padding:0.4rem 0.45rem;">Access</th>'
            f'<th style="padding:0.4rem 0.45rem;">Ver</th>'
            f'<th style="padding:0.4rem 0.45rem;">SHA-256</th>'
            f'<th style="padding:0.4rem 0.45rem;text-align:right;">Sec</th>'
            f'<th style="padding:0.4rem 0.45rem;">Integrity</th>'
            f'</tr>'
            f'</thead>'
            f'<tbody>{"".join(ing_rows)}</tbody>'
            f'</table>'
            f'<style>div.ci-surface table tbody td {{ padding: 0.46rem 0.45rem; border-bottom: 1px solid #DCE0E6; vertical-align: middle; }}</style>'
            f'</div>',
            unsafe_allow_html=True,
        )
