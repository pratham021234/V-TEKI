"""Screen 1 — Governance Overview ('The Privacy Radar') in Cleanroom Optical Lab style."""

from __future__ import annotations

import html
from datetime import datetime, timezone

import altair as alt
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
from dashboard.utils.formatting import format_ratio_pct


def render_overview_page(
    client: DataSentinelAPIClient,
    navigate,
    *,
    scope_source_id: str | None = None,
) -> None:
    """Render the asymmetric 55/45 Privacy Radar ledger using live backend data."""
    render_page_header(
        "The Privacy Radar · Workspace 01",
        "Governance Overview",
        "Controlled optical view of your registered data landscape, sensitivity exposure, metadata hygiene, and review queue.",
    )

    col_meta, col_refresh = st.columns([5.2, 1.0])
    with col_refresh:
        if st.button("Refresh Ledger", key="ov_refresh", width="stretch"):
            st.session_state["last_overview_refresh"] = datetime.now(timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
            st.rerun()

    try:
        analytics = client.get_governance_analytics()
        sources = client.list_sources()
        findings = client.list_findings(active_only=True)
        classifications = client.list_classifications()
    except APIError as exc:
        render_api_error(exc.message)
        return

    refreshed = st.session_state.get(
        "last_overview_refresh",
        datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
    )
    st.session_state["last_overview_refresh"] = refreshed

    scope_note = f"Scope: {scope_source_id}" if scope_source_id else "Scope: ALL SOURCES"
    with col_meta:
        st.markdown(
            f'<div class="ds-mono" style="font-size:0.71rem;color:#54686B;padding-top:0.42rem;">'
            f"{html.escape(scope_note)} &nbsp;·&nbsp; Live snapshot {html.escape(refreshed)}"
            "</div>",
            unsafe_allow_html=True,
        )

    # Apply display-only source scope when selected.
    scoped_sources = (
        [s for s in sources if s["source_id"] == scope_source_id]
        if scope_source_id
        else sources
    )
    scoped_findings = (
        [f for f in findings if f["source_id"] == scope_source_id]
        if scope_source_id
        else findings
    )
    scoped_cls = (
        [c for c in classifications if c["source_id"] == scope_source_id]
        if scope_source_id
        else classifications
    )

    if scope_source_id:
        sources_scanned = sum(1 for s in scoped_sources if s.get("scan_status") == "COMPLETED")
        columns_profiled = len(scoped_cls)
        high_sev_open = sum(
            1
            for f in scoped_findings
            if f.get("status") == "OPEN" and f.get("severity") in {"high", "critical"}
        )
        awaiting_cls_review = sum(1 for c in scoped_cls if c.get("requires_review"))
        sens_map: dict[str, int] = {}
        for c in scoped_cls:
            lvl = c["sensitivity_level"]
            sens_map[lvl] = sens_map.get(lvl, 0) + 1
    else:
        inv = analytics["inventory"]
        health = analytics["governance_health"]
        sources_scanned = inv["total_completed_scans"]
        columns_profiled = inv["total_discovered_columns"]
        high_sev_open = health["open_high_severity_findings"]
        awaiting_cls_review = sum(1 for c in classifications if c.get("requires_review"))
        sens_map = analytics.get("sensitivity_overview", {})

    # 55% / 45% asymmetric laboratory ledger
    left, right = st.columns([1.22, 1.0], gap="large")

    with left:
        render_section_title("Coverage & Risk Ledger")
        st.markdown(
            f"""
            <div class="ds-ledger-grid">
                <div class="ds-ledger-cell">
                    <div class="ds-ledger-label">Sources Scanned</div>
                    <div class="ds-ledger-value ds-accent-teal">{sources_scanned}</div>
                    <div class="ds-ledger-note">{len(scoped_sources)} registered source(s) in view</div>
                </div>
                <div class="ds-ledger-cell">
                    <div class="ds-ledger-label">Columns Profiled</div>
                    <div class="ds-ledger-value">{columns_profiled}</div>
                    <div class="ds-ledger-note">Aggregate statistics persisted</div>
                </div>
                <div class="ds-ledger-cell">
                    <div class="ds-ledger-label">High-Severity Open Findings</div>
                    <div class="ds-ledger-value ds-accent-crimson">{high_sev_open}</div>
                    <div class="ds-ledger-note">{len(scoped_findings)} total active finding(s) in view</div>
                </div>
                <div class="ds-ledger-cell">
                    <div class="ds-ledger-label">Awaiting Classification Review</div>
                    <div class="ds-ledger-value ds-accent-amber">{awaiting_cls_review}</div>
                    <div class="ds-ledger-note">Ambiguous or uninformative columns</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        render_section_title("Sensitivity Distribution")
        sens_order = ["RESTRICTED", "CONFIDENTIAL", "REVIEW_REQUIRED", "INTERNAL", "PUBLIC"]
        sens_palette = {
            "RESTRICTED": "#BE123C",
            "CONFIDENTIAL": "#C2410C",
            "REVIEW_REQUIRED": "#B45309",
            "INTERNAL": "#475569",
            "PUBLIC": "#0F766E",
        }
        sens_rows = [
            {"Level": lvl, "Count": int(sens_map.get(lvl, 0))}
            for lvl in sens_order
        ]
        if any(r["Count"] > 0 for r in sens_rows):
            df_sens = pd.DataFrame(sens_rows)
            chart = (
                alt.Chart(df_sens)
                .mark_bar(cornerRadiusEnd=3, size=22)
                .encode(
                    x=alt.X("Count:Q", title="Columns", axis=alt.Axis(tickMinStep=1, gridColor="#DCE4E4")),
                    y=alt.Y("Level:N", sort=sens_order, title=None, axis=alt.Axis(labelFont="JetBrains Mono", labelFontSize=11)),
                    color=alt.Color(
                        "Level:N",
                        scale=alt.Scale(
                            domain=sens_order,
                            range=[sens_palette[k] for k in sens_order],
                        ),
                        legend=None,
                    ),
                    tooltip=["Level", "Count"],
                )
                .configure_view(stroke=None)
                .properties(height=210, background="#FFFFFF")
            )
            with st.container(border=True):
                st.altair_chart(chart, width="stretch")
        else:
            render_empty_state("No classifications in scope", "Run scan and classification on a source to populate sensitivity metrics.")

    with right:
        render_section_title("Metadata Hygiene")
        hygiene_gaps: list[tuple[str, str, str]] = []
        for s in scoped_sources:
            sname = s["source_name"]
            if not (s.get("owner") or "").strip():
                hygiene_gaps.append((sname, "OWNER MISSING", "POL-002"))
            if not (s.get("description") or "").strip():
                hygiene_gaps.append((sname, "DESCRIPTION MISSING", "POL-003"))
            if not (s.get("business_purpose") or "").strip():
                hygiene_gaps.append((sname, "PURPOSE MISSING", "POL-004"))

        if not hygiene_gaps:
            st.markdown(
                '<div class="ds-card">'
                f"{badge_html('OK')} &nbsp; <strong>All registry metadata fields populated</strong>"
                '<div style="font-size:0.78rem;color:#54686B;margin-top:0.35rem;">'
                "Owner, description, and business purpose are declared for every source in scope."
                "</div></div>",
                unsafe_allow_html=True,
            )
        else:
            for sname, gap_label, pol_code in hygiene_gaps:
                st.markdown(
                    f"""
                    <div class="ds-card ds-card-dashed-amber" style="padding:0.7rem 0.9rem;margin-bottom:0.55rem;">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;">
                            <strong style="font-size:0.88rem;color:#0B1F23;">{html.escape(sname)}</strong>
                            <span>{badge_html(gap_label)}</span>
                        </div>
                        <div class="ds-mono" style="font-size:0.7rem;color:#54686B;margin-top:0.25rem;">
                            Indicator: {html.escape(pol_code)} · Missing registry metadata (never invented)
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        # Compact operational indicators (global backend ratios; clearly labeled)
        render_section_title("Operational Indicators (Not Compliance Scores)")
        health = analytics["governance_health"]
        rem = analytics["remediations"]
        formulas = health.get("formula_notes", {})
        if scope_source_id:
            st.caption("Indicator ratios below reflect the full registered portfolio (`GET /api/analytics/governance`).")
        st.markdown(
            f"""
            <div class="ds-card" style="padding:0.85rem 1rem;">
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.75rem;">
                    <div>
                        <div class="ds-ledger-label">Metadata Completeness</div>
                        <div class="ds-tabular" style="font-size:1.35rem;font-weight:700;color:#0F766E;">{format_ratio_pct(health['metadata_completeness_ratio'])}</div>
                    </div>
                    <div>
                        <div class="ds-ledger-label">Review Backlog Ratio</div>
                        <div class="ds-tabular" style="font-size:1.35rem;font-weight:700;color:#B45309;">{format_ratio_pct(health['classification_review_backlog_ratio'])}</div>
                    </div>
                    <div>
                        <div class="ds-ledger-label">Remediation Completion</div>
                        <div class="ds-tabular" style="font-size:1.35rem;font-weight:700;color:#0B1F23;">{format_ratio_pct(health['remediation_completion_ratio'])}</div>
                    </div>
                    <div>
                        <div class="ds-ledger-label">Overdue Remediations</div>
                        <div class="ds-tabular" style="font-size:1.35rem;font-weight:700;color:{'#BE123C' if rem['overdue'] > 0 else '#475569'};">{rem['overdue']}</div>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.expander("View exact indicator formulas & disclaimer"):
            for k, desc in formulas.items():
                st.markdown(f"- `{k}`: {desc}")
            st.caption(analytics.get("disclaimer", ""))

        b1, b2 = st.columns(2)
        with b1:
            if st.button("Open Specimen Bench", key="ov_go_src", width="stretch"):
                navigate("Data Sources")
        with b2:
            if st.button("Open Triage Desk", key="ov_go_fnd", width="stretch"):
                navigate("Governance Findings")

    # Signature Context vs Regex Spotlight (100% live API data)
    render_section_title("Context vs Regex Spotlight — Same Pattern, Different Meaning")
    src_names = {s["source_id"]: s["source_name"] for s in sources}
    nid_cls = next((c for c in classifications if c["column_name"] == "national_id"), None)
    ord_cls = next((c for c in classifications if c["column_name"] == "order_number"), None)

    if nid_cls and ord_cls:
        nid_ev = nid_cls.get("evidence", {}).get("signals", {})
        ord_ev = ord_cls.get("evidence", {}).get("signals", {})
        nid_16 = int(nid_ev.get("format_categories", {}).get("digits_16", 0))
        nid_nn = int(nid_ev.get("non_null_count", 0))
        ord_16 = int(ord_ev.get("format_categories", {}).get("digits_16", 0))
        ord_nn = int(ord_ev.get("non_null_count", 0))

        st.markdown(
            f"""
            <div class="ds-compare-grid">
                <div class="ds-compare-card ds-compare-card-restricted">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;">
                        <span class="ds-mono" style="font-size:0.78rem;font-weight:600;color:#0B1F23;">
                            {html.escape(src_names.get(nid_cls['source_id'], nid_cls['source_id']))} &middot; national_id
                        </span>
                        <span>{badge_html(nid_cls['sensitivity_level'])}</span>
                    </div>
                    <div style="font-size:1.15rem;font-weight:700;color:#BE123C;margin:0.4rem 0 0.25rem 0;">
                        {html.escape(nid_cls['detected_type'])}
                    </div>
                    <div class="ds-pill-row">
                        {evidence_pill_html(f"16-DIGIT SHAPE: {nid_16}/{nid_nn}")}
                        {evidence_pill_html(f"RULE SCORE: {nid_cls['confidence']:.0f}/100")}
                        {evidence_pill_html("RAW VALUES OMITTED", teal=True)}
                    </div>
                    <div style="font-size:0.8rem;color:#54686B;">{html.escape(nid_cls['rationale'])}</div>
                </div>
                <div class="ds-compare-card ds-compare-card-internal">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;">
                        <span class="ds-mono" style="font-size:0.78rem;font-weight:600;color:#0B1F23;">
                            {html.escape(src_names.get(ord_cls['source_id'], ord_cls['source_id']))} &middot; order_number
                        </span>
                        <span>{badge_html(ord_cls['sensitivity_level'])}</span>
                    </div>
                    <div style="font-size:1.15rem;font-weight:700;color:#475569;margin:0.4rem 0 0.25rem 0;">
                        {html.escape(ord_cls['detected_type'])}
                    </div>
                    <div class="ds-pill-row">
                        {evidence_pill_html(f"16-DIGIT SHAPE: {ord_16}/{ord_nn}")}
                        {evidence_pill_html(f"RULE SCORE: {ord_cls['confidence']:.0f}/100")}
                        {evidence_pill_html("FALSE-POSITIVE GUARD", teal=True)}
                    </div>
                    <div style="font-size:0.8rem;color:#54686B;">{html.escape(ord_cls['rationale'])}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        render_callout(
            "Matching value patterns do not establish matching semantic meaning. DataSentinel evaluates column naming and source business context before asserting a sensitive identifier."
        )
    else:
        render_empty_state(
            "Spotlight unavailable",
            "Classify HR Records (national_id) and E-Commerce Orders (order_number) to populate the context comparison.",
        )
