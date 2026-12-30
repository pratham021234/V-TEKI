"""Screen 2A — Data Sources ('The Specimen Bench') master-detail inventory & actions."""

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
from dashboard.utils.formatting import display_or_missing, format_timestamp


def _derive_pattern_match_pill(cls_item: dict | None) -> str:
    """Return a real pattern-match percentage pill ONLY when supported by profile signals."""
    if not cls_item:
        return ""
    signals = cls_item.get("evidence", {}).get("signals", {})
    for key in ("email_ratio", "phone_ratio", "digits_16_ratio", "alpha_ratio", "code_id_ratio", "date_ratio"):
        ratio = signals.get(key)
        if isinstance(ratio, (int, float)) and ratio > 0:
            return evidence_pill_html(
                f"{round(float(ratio) * 100)}% PATTERN MATCH",
                tooltip=f"Computed from backend aggregate signal '{key}'. Raw values omitted.",
            )
    return ""


def render_sources_page(
    client: DataSentinelAPIClient,
    *,
    scope_source_id: str | None = None,
) -> None:
    """Render the Specimen Bench source strip, profiling matrix, and management tools."""
    render_page_header(
        "The Specimen Bench · Workspace 02",
        "Data Sources & Profiling",
        "Inspect registered data specimens, aggregate column profiles, classification signals, and run controlled in-memory discovery scans.",
    )

    tab_bench, tab_reg = st.tabs(["Specimen Bench & Inspector", "Register New Source"])

    with tab_bench:
        try:
            all_sources = client.list_sources()
        except APIError as exc:
            render_api_error(exc.message)
            return

        sources = (
            [s for s in all_sources if s["source_id"] == scope_source_id]
            if scope_source_id
            else all_sources
        )
        if not sources:
            render_empty_state("No matching sources", "Adjust the source scope or register a new CSV source.")
            return

        # Top source specimen strip
        render_section_title("Source Specimen Strip")
        strip_cols = st.columns(min(len(sources), 4))
        for idx, src in enumerate(sources):
            col = strip_cols[idx % len(strip_cols)]
            missing_badges = []
            if not (src.get("owner") or "").strip():
                missing_badges.append(badge_html("OWNER MISSING"))
            if not (src.get("description") or "").strip():
                missing_badges.append(badge_html("DESCRIPTION MISSING"))
            if not (src.get("business_purpose") or "").strip():
                missing_badges.append(badge_html("PURPOSE MISSING"))
            is_selected = st.session_state.get("selected_source_id") == src["source_id"]
            card_cls = "ds-card ds-card-active" if is_selected else "ds-card"
            with col:
                st.markdown(
                    f"""
                    <div class="{card_cls}" style="min-height:142px;margin-bottom:0.35rem;">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:0.3rem;">
                            <span class="ds-mono" style="font-size:0.7rem;color:#54686B;font-weight:600;">{html.escape(src['source_id'])}</span>
                            <span>{badge_html(src.get('scan_status'))}</span>
                        </div>
                        <div style="font-size:0.98rem;font-weight:700;color:#0B1F23;margin:0.32rem 0 0.2rem 0;">
                            {html.escape(src['source_name'])}
                        </div>
                        <div style="font-size:0.76rem;color:#54686B;">
                            Owner: {html.escape(display_or_missing(src.get('owner')))}<br/>
                            Access: <code>{html.escape(display_or_missing(src.get('access_level')))}</code>
                        </div>
                        <div style="margin-top:0.45rem;display:flex;flex-wrap:wrap;gap:0.25rem;">
                            {''.join(missing_badges)}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button(
                    "Selected" if is_selected else "Inspect Specimen",
                    key=f"spec_btn_{src['source_id']}",
                    type="primary" if is_selected else "secondary",
                    width="stretch",
                ):
                    st.session_state["selected_source_id"] = src["source_id"]
                    st.rerun()

        # Resolve active source selection cleanly
        valid_ids = [s["source_id"] for s in sources]
        if st.session_state.get("selected_source_id") not in valid_ids:
            st.session_state["selected_source_id"] = valid_ids[0]
        selected = next(s for s in sources if s["source_id"] == st.session_state["selected_source_id"])
        sid = selected["source_id"]

        render_section_title(f"Specimen Detail · {sid} — {selected['source_name']}")
        st.markdown(
            f"""
            <div class="ds-card">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                    <strong style="font-size:1.04rem;color:#0B1F23;">{html.escape(selected['source_name'])} <span class="ds-mono" style="font-size:0.82rem;color:#54686B;">({html.escape(sid)})</span></strong>
                    <span>{badge_html(selected.get('scan_status'))}</span>
                </div>
                <div class="ds-pill-row">
                    {evidence_pill_html("RAW VALUES OMITTED", teal=True)}
                    {evidence_pill_html("INSPECTED IN MEMORY", teal=True)}
                    {evidence_pill_html(f"DATASET REF: {selected['file_path']}")}
                </div>
                <div style="font-size:0.82rem;color:#0B1F23;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.35rem 1.2rem;margin-top:0.35rem;">
                    <div><strong>Owner:</strong> {html.escape(display_or_missing(selected.get('owner')))}</div>
                    <div><strong>Access Level:</strong> <code>{html.escape(display_or_missing(selected.get('access_level')))}</code></div>
                    <div><strong>Description:</strong> {html.escape(display_or_missing(selected.get('description')))}</div>
                    <div><strong>Business Purpose:</strong> {html.escape(display_or_missing(selected.get('business_purpose')))}</div>
                    <div><strong>Last Scanned:</strong> <span class="ds-mono">{html.escape(format_timestamp(selected.get('last_scanned_at')))}</span></div>
                    <div><strong>SHA-256 Prefix:</strong> <code>{html.escape((selected.get('file_hash') or '—')[:16])}</code></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        sub_prof, sub_hist, sub_fnd, sub_edit, sub_scan = st.tabs(
            ["Column Profiling Matrix", "Scan History", "Source Findings", "Edit Metadata", "Run Scan"]
        )

        with sub_prof:
            try:
                profile = client.get_source_profile(sid)
                cls_summary = client.list_source_classifications(sid)
                cls_by_col = {c["column_name"]: c for c in cls_summary.get("classifications", [])}

                st.caption(
                    f"Latest completed scan: `{profile['scan_id']}` (v{profile['scan_version']}) · "
                    f"{profile['row_count']} rows · {profile['column_count']} columns · aggregate statistics only."
                )
                rows = []
                for c in profile["columns"]:
                    ci = cls_by_col.get(c["column_name"])
                    rows.append(
                        {
                            "Column": c["column_name"],
                            "Data Type": c["inferred_data_type"],
                            "Null %": f"{c['null_percentage']:.1f}%",
                            "Distinct": c["distinct_count"],
                            "Completeness": f"{c['completeness_percentage']:.1f}%",
                            "Category": ci["detected_type"] if ci else "—",
                            "Sensitivity": ci["sensitivity_level"] if ci else "—",
                            "Confidence": f"{ci['confidence']:.0f}/100" if ci else "—",
                            "Review": "YES" if (ci and ci["requires_review"]) else "NO",
                        }
                    )
                st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

                # Safe frosted evidence readout for one column
                col_choice = st.selectbox(
                    "Inspect column evidence pills & rationale",
                    options=[c["column_name"] for c in profile["columns"]],
                    key=f"ev_col_{sid}",
                )
                chosen_cls = cls_by_col.get(col_choice)
                chosen_prof = next(c for c in profile["columns"] if c["column_name"] == col_choice)
                if chosen_cls:
                    match_pill = _derive_pattern_match_pill(chosen_cls)
                    st.markdown(
                        f"""
                        <div class="ds-card">
                            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                                <strong class="ds-mono">{html.escape(sid)}.{html.escape(col_choice)}</strong>
                                <span>{badge_html(chosen_cls['detected_type'])} &nbsp; {badge_html(chosen_cls['sensitivity_level'])}</span>
                            </div>
                            <div class="ds-pill-row">
                                {match_pill}
                                {evidence_pill_html("RAW VALUES OMITTED", teal=True)}
                                {evidence_pill_html("INSPECTED IN MEMORY", teal=True)}
                                {evidence_pill_html(f"RULE: {chosen_cls['rule_id']}")}
                            </div>
                            <div style="font-size:0.84rem;color:#0B1F23;">{html.escape(chosen_cls['rationale'])}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with st.expander(f"Aggregate format shape distribution for `{col_choice}`"):
                    st.json(chosen_prof.get("format_distribution", {}))
            except APIError as exc:
                if exc.status_code == 404:
                    render_empty_state("No completed profile", "Run a scan to discover and profile columns for this source.")
                else:
                    render_api_error(exc.message)

        with sub_hist:
            try:
                scans = client.list_source_scans(sid)
                if not scans:
                    render_empty_state("No scan history", "No scans have been executed for this source yet.")
                else:
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Scan ID": sc["scan_id"],
                                    "Version": sc["scan_version"],
                                    "Status": sc["status"],
                                    "Rows": sc["rows_processed"],
                                    "Columns": sc["columns_discovered"],
                                    "Error Category": sc["error_category"] or "—",
                                    "Started": format_timestamp(sc["started_at"]),
                                    "Completed": format_timestamp(sc["completed_at"]),
                                }
                                for sc in scans
                            ]
                        ),
                        width="stretch",
                        hide_index=True,
                    )
            except APIError as exc:
                render_api_error(exc.message)

        with sub_fnd:
            try:
                src_findings = client.list_source_findings(sid)
                if not src_findings:
                    render_empty_state("No findings", "No governance findings are recorded for this source.")
                else:
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Finding ID": f["finding_id"],
                                    "Policy": f["policy_id"],
                                    "Scope": f["column_scope"],
                                    "Severity": f["severity"].upper(),
                                    "Status": f["status"],
                                    "Review": f["review_status"],
                                    "Title": f["title"],
                                }
                                for f in src_findings
                            ]
                        ),
                        width="stretch",
                        hide_index=True,
                    )
            except APIError as exc:
                render_api_error(exc.message)

        with sub_edit:
            render_callout(
                "Updating source metadata changes governance declarations only and does not prove underlying dataset contents or runtime IAM controls have changed.",
                warning=True,
            )
            with st.form(key=f"edit_source_{sid}"):
                new_name = st.text_input("Source Name", value=selected["source_name"])
                new_owner = st.text_input("Owner (leave blank for Missing)", value=selected.get("owner") or "")
                new_access = st.text_input("Access Level (e.g., all_staff, internal, restricted)", value=selected.get("access_level") or "")
                new_desc = st.text_area("Description", value=selected.get("description") or "")
                new_purpose = st.text_area("Business Purpose", value=selected.get("business_purpose") or "")
                if st.form_submit_button("Save Metadata Updates", type="primary"):
                    try:
                        client.update_source(
                            sid,
                            {
                                "source_name": new_name,
                                "owner": new_owner.strip() or None,
                                "access_level": new_access.strip() or None,
                                "description": new_desc.strip() or None,
                                "business_purpose": new_purpose.strip() or None,
                            },
                        )
                        st.success("Source metadata updated. Re-evaluate policies to refresh findings.")
                        st.rerun()
                    except APIError as exc:
                        render_api_error(exc.message)

        with sub_scan:
            render_callout(
                "Scanning reads the registered CSV file strictly in memory inside the backend, validates structure, and persists aggregate column statistics only."
            )
            confirm_scan = st.checkbox(
                f"Confirm discovery and profiling scan on {selected['source_name']} ({sid}).",
                key=f"confirm_scan_{sid}",
            )
            if st.button("Run Scan Now", type="primary", disabled=not confirm_scan, key=f"run_scan_{sid}"):
                st.markdown('<div class="ds-scanline"></div>', unsafe_allow_html=True)
                with st.spinner("Running metadata discovery and in-memory profiling..."):
                    try:
                        res = client.scan_source(sid)
                        st.success(
                            f"Scan `{res['scan_id']}` (v{res['scan_version']}) completed: "
                            f"**{res['rows_processed']}** rows processed, **{res['columns_discovered']}** columns discovered."
                        )
                    except APIError as exc:
                        render_api_error(exc.message)

    with tab_reg:
        render_callout(
            "Only CSV files located inside the backend's approved synthetic data directory are accepted (e.g., `data/customers.csv`). Path traversal and external paths are rejected."
        )
        with st.form("register_source_form", clear_on_submit=True):
            reg_name = st.text_input("Source Name *")
            reg_type = st.selectbox("Source Type *", ["CSV"])
            reg_path = st.text_input("Relative CSV Path *", placeholder="data/example.csv")
            reg_owner = st.text_input("Owner (optional — leave blank if unknown)")
            reg_access = st.text_input("Access Level (optional — e.g., all_staff, internal, restricted)")
            reg_desc = st.text_area("Description (optional)")
            reg_purpose = st.text_area("Business Purpose (optional)")
            if st.form_submit_button("Register Source", type="primary"):
                if not reg_name.strip() or not reg_path.strip():
                    st.warning("Source Name and Relative CSV Path are required.")
                else:
                    try:
                        created = client.create_source(
                            {
                                "source_name": reg_name.strip(),
                                "source_type": reg_type,
                                "file_path": reg_path.strip(),
                                "owner": reg_owner.strip() or None,
                                "access_level": reg_access.strip() or None,
                                "description": reg_desc.strip() or None,
                                "business_purpose": reg_purpose.strip() or None,
                            }
                        )
                        st.success(f"Registered **{created['source_name']}** as `{created['source_id']}`.")
                    except APIError as exc:
                        render_api_error(exc.message)
