"""Screen 2B — Data Classification inventory & safe evidence inspector."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from dashboard.api_client import APIError, DataSentinelAPIClient
from dashboard.components.ui import (
    badge_html,
    evidence_pill_html,
    render_api_error,
    render_callout,
    render_empty_state,
    render_page_header,
    render_section_title,
)


def _match_ratio_pill(item: dict) -> str:
    signals = item.get("evidence", {}).get("signals", {})
    for key in ("email_ratio", "phone_ratio", "digits_16_ratio", "alpha_ratio", "code_id_ratio", "date_ratio"):
        ratio = signals.get(key)
        if isinstance(ratio, (int, float)) and ratio > 0:
            return evidence_pill_html(
                f"{round(float(ratio) * 100)}% PATTERN MATCH",
                tooltip=f"Derived from aggregate signal '{key}'. Raw values omitted.",
            )
    return ""


def render_classification_page(
    client: DataSentinelAPIClient,
    *,
    scope_source_id: str | None = None,
) -> None:
    """Render deterministic classification results and frosted-glass safe evidence."""
    render_page_header(
        "The Specimen Bench · Classification",
        "Data Classification",
        "Deterministic, context-aware PII classifications, sensitivity levels, heuristic scores, and uncertainty flags computed from aggregate profiles.",
    )

    try:
        sources = client.list_sources()
        include_inactive = st.checkbox("Include superseded / inactive historical classifications", value=False)
        classifications = client.list_classifications(include_inactive=include_inactive)
    except APIError as exc:
        render_api_error(exc.message)
        return

    source_names = {s["source_id"]: s["source_name"] for s in sources}

    with st.expander("Run Classification on a Source"):
        st.caption(
            "Classification evaluates persisted aggregate profiles only (no raw CSV reads, no LLMs). "
            "It never executes automatically on page refresh."
        )
        if sources:
            src_opts = {f"{s['source_id']} — {s['source_name']}": s["source_id"] for s in sources}
            chosen_src = st.selectbox("Target source", list(src_opts.keys()), key="cls_run_src")
            if st.button("Classify Selected Source", type="primary"):
                st.markdown('<div class="ds-scanline"></div>', unsafe_allow_html=True)
                with st.spinner("Running context-aware deterministic classification..."):
                    try:
                        summary = client.classify_source(src_opts[chosen_src])
                        st.success(
                            f"Evaluated **{summary['total_columns_evaluated']}** columns "
                            f"({summary['classified_columns']} classified, {summary['unknown_columns']} unknown, "
                            f"{summary['review_required_columns']} review required)."
                        )
                        st.rerun()
                    except APIError as exc:
                        render_api_error(exc.message)

    if not classifications:
        render_empty_state("No classifications available", "Scan and classify a registered source to populate this inventory.")
        return

    # Filters (honors top telemetry scope by default)
    f1, f2, f3, f4, f5 = st.columns(5)
    with f1:
        src_opts_list = ["All"] + sorted(source_names.keys())
        default_src_idx = src_opts_list.index(scope_source_id) if scope_source_id in src_opts_list else 0
        src_filter = st.selectbox("Source", src_opts_list, index=default_src_idx)
    with f2:
        cat_filter = st.selectbox("Category", ["All"] + sorted({c["detected_type"] for c in classifications}))
    with f3:
        sens_filter = st.selectbox("Sensitivity", ["All"] + sorted({c["sensitivity_level"] for c in classifications}))
    with f4:
        band_filter = st.selectbox("Confidence Band", ["All", "VERY_STRONG", "STRONG", "MODERATE", "WEAK"])
    with f5:
        rev_filter = st.selectbox("Review Required", ["All", "Yes", "No"])

    filtered = [
        c for c in classifications
        if (src_filter == "All" or c["source_id"] == src_filter)
        and (cat_filter == "All" or c["detected_type"] == cat_filter)
        and (sens_filter == "All" or c["sensitivity_level"] == sens_filter)
        and (band_filter == "All" or c["confidence_band"] == band_filter)
        and (
            rev_filter == "All"
            or (rev_filter == "Yes" and c["requires_review"])
            or (rev_filter == "No" and not c["requires_review"])
        )
    ]

    render_callout(
        "Confidence scores (0–100) are deterministic heuristic rule scores, not statistically calibrated probabilities or legal compliance determinations."
    )

    if not filtered:
        render_empty_state("No matching classifications", "Adjust the filters above.")
        return

    df = pd.DataFrame(
        [
            {
                "Source": f"{c['source_id']} ({source_names.get(c['source_id'], '')})",
                "Column": c["column_name"],
                "Category": c["detected_type"],
                "Sensitivity": c["sensitivity_level"],
                "Confidence": round(c["confidence"], 1),
                "Band": c["confidence_band"],
                "Review Required": "Yes" if c["requires_review"] else "No",
                "Active": "Yes" if c["is_active"] else "No",
                "Rule": c["rule_id"],
            }
            for c in filtered
        ]
    )
    st.dataframe(df, width="stretch", hide_index=True)

    render_section_title("Classification Evidence Sheet")
    detail_opts = {
        f"{c['source_id']}.{c['column_name']} — {c['detected_type']} ({c['classification_id']})": c
        for c in filtered
    }
    item = detail_opts[st.selectbox("Inspect classification", list(detail_opts.keys()))]
    match_pill = _match_ratio_pill(item)

    st.markdown(
        f"""
        <div class="ds-card">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                <strong style="font-size:1.02rem;color:#0B1F23;">{html.escape(item['source_id'])} ({html.escape(source_names.get(item['source_id'], ''))}) &middot; <code>{html.escape(item['column_name'])}</code></strong>
                <span>{badge_html(item['detected_type'])} &nbsp; {badge_html(item['sensitivity_level'])} &nbsp; {badge_html(item['confidence_band'])}</span>
            </div>
            <div class="ds-pill-row">
                {match_pill}
                {evidence_pill_html("RAW VALUES OMITTED", teal=True)}
                {evidence_pill_html("INSPECTED IN MEMORY", teal=True)}
                {evidence_pill_html(f"SCORE: {item['confidence']:.1f}/100")}
            </div>
            <div style="font-size:0.82rem;color:#54686B;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.3rem;">
                <div><strong>Rule ID:</strong> <code>{html.escape(item['rule_id'])}</code></div>
                <div><strong>Method:</strong> <code>{html.escape(item['detection_method'])}</code></div>
                <div><strong>Review Required:</strong> {"Yes" if item['requires_review'] else "No"} (Uncertain: {"Yes" if item['is_uncertain'] else "No"})</div>
                <div><strong>Scan ID:</strong> <code>{html.escape(item['scan_id'])}</code></div>
            </div>
            <div style="margin-top:0.6rem;font-size:0.86rem;color:#0B1F23;">
                <strong>Rationale:</strong> {html.escape(item['rationale'])}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander("Safe Aggregate Evidence JSON (Zero Raw Values)"):
        st.json(item.get("evidence", {}))
