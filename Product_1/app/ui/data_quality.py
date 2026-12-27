"""Data Quality & Ingestion Center — The Airlock (Forensic Editorial)."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import (
    INK,
    INK_MUTED,
    LOW,
    QUARANTINE,
    apply_plotly_theme,
    kpi_card,
    page_header,
    pipeline_html,
    section_heading,
)


def render(client: RiskRadarClient) -> None:
    page_header(
        "The Airlock — Data Quality & Ingestion",
        "Controlled idempotent ingestion station: inspect dataset manifests, monitor quality gates, and trace every quarantined record.",
        kicker="LENS 04 · DATA INGESTION & QUARANTINE",
    )

    user = st.session_state.get("user", {})
    is_admin = user.get("role") == "admin"

    # Trigger ingestion & batch scoring station (exact existing actions preserved)
    act1, act2, act3, act4 = st.columns([1.4, 1.4, 1.35, 1.9])
    with act1:
        selected_ds = st.selectbox(
            "Dataset Scope",
            options=["", "customers", "devices", "login_events", "transactions", "reviewed_outcomes"],
            format_func=lambda x: "All Datasets (Ordered)" if x == "" else x,
            label_visibility="collapsed",
        )
    with act2:
        if st.button("▶ Run Idempotent Ingestion", type="primary", use_container_width=True):
            try:
                res = client.trigger_ingestion(dataset_name=selected_ds or None)
                st.success(
                    f"Run `{res['run_id']}` ({res.get('dataset_scope', 'all')}) completed: "
                    f"inserted **{res['total_inserted']}**, "
                    f"normalized **{res.get('total_normalized', 0)}**, "
                    f"duplicates skipped **{res['duplicates_skipped']}**, "
                    f"conflicts **{res.get('conflicts_quarantined', 0)}**, "
                    f"quarantined **{res['quarantined_records']}** (new: {res['quarantined_new']})."
                )
            except ApiError as exc:
                st.error(f"Ingestion blocked (HTTP {exc.status_code}): {exc.message}")
    with act3:
        if st.button("↻ Run Full Batch Scoring", use_container_width=True):
            try:
                res = client.score_batch("2026-10-31T23:59:59Z", include_default_history=True)
                st.success(f"Scored **{res['customers_scored']}** customers across historical cutoffs.")
            except ApiError as exc:
                st.error(f"Batch scoring blocked (HTTP {exc.status_code}): {exc.message}")
    with act4:
        if not is_admin:
            st.caption("Signed in as **Analyst**. Admin-only ingestion and quarantine actions are enforced by the backend (HTTP 403).")
        else:
            st.caption("Signed in as **Administrator**. All ingestion runs and quarantine inspections are logged to the audit trail.")

    # Live Airlock Pipeline & Data Quality Scorecard from /api/v1/ingestion/quality
    try:
        qual = client.ingestion_quality()
        qsum = qual.get("summary", {})
        db_cnt = qual.get("database_counts", {})
        total_raw = qsum.get("total_received", 0)
        usable = qsum.get("valid_clean", 0) + qsum.get("normalized", 0)
        dupes = qsum.get("duplicates", 0)
        rej = qsum.get("rejected_quarantined", 0)
        db_total = sum(db_cnt.get(k, 0) for k in ("customers", "devices", "login_events", "transactions", "reviewed_outcomes"))

        section_heading("Airlock Pipeline Flow", f"OVERALL QUALITY: {qsum.get('overall_quality_score', 0):.2f}%")
        st.markdown(
            pipeline_html(
                [
                    {
                        "label": "01 · Raw Data Received",
                        "value": f"{total_raw:,}",
                        "meta": "5 CSV source files (seed-42 manifest)",
                        "accent": INK,
                    },
                    {
                        "label": "02 · Validation & Deduplication",
                        "value": f"{usable:,} usable",
                        "meta": f"{qsum.get('normalized', 0):,} normalized · {dupes:,} duplicates skipped",
                        "accent": LOW,
                    },
                    {
                        "label": "03 · Database / Quarantine",
                        "value": f"{db_total:,} / {db_cnt.get('quarantine_records', rej):,}",
                        "meta": f"Clean persisted rows · {rej:,} raw quarantined",
                        "accent": QUARANTINE if rej else LOW,
                    },
                ]
            ),
            unsafe_allow_html=True,
        )

        qc1, qc2, qc3, qc4, qc5 = st.columns(5)
        with qc1:
            kpi_card("Overall Quality", f"{qsum.get('overall_quality_score', 0):.2f}%", f"{usable} / {total_raw} usable", accent=LOW)
        with qc2:
            kpi_card("Normalized", qsum.get("normalized", 0), "Cleaned valid rows", accent=INK)
        with qc3:
            kpi_card("Duplicates", dupes, "Skipped idempotently", accent=INK_MUTED)
        with qc4:
            kpi_card("Quarantined (Raw)", rej, f"DB rows: {db_cnt.get('quarantine_records', 0)}", accent=QUARANTINE)
        with qc5:
            kpi_card("DB Source Rows", db_total, "Clean persisted total", accent=LOW)

        ds_qual_rows = [
            {
                "Dataset": name,
                "Raw Received": d["total_received"],
                "Valid Clean": d["valid_clean"],
                "Normalized": d["normalized"],
                "Duplicates": d["duplicates"],
                "Rejected": d["rejected_quarantined"],
                "Quality Score %": d["quality_score"],
                "Persisted DB Rows": db_cnt.get(name, 0),
            }
            for name, d in qual.get("datasets", {}).items()
        ]
        st.dataframe(pd.DataFrame(ds_qual_rows), use_container_width=True, hide_index=True)
    except ApiError as exc:
        st.warning(f"Live quality scorecard unavailable: {exc.message}")

    # Dataset manifest summary
    try:
        manifest = client.manifest()
        section_heading("Synthetic Dataset Manifest", f"SEED {manifest.get('seed', '—')}")
        files_info = manifest.get("files", {})
        f_rows = [
            {
                "File": fname,
                "Raw Rows": info["row_count"],
                "SHA-256 (prefix)": info["sha256"][:16] + "...",
                "Columns": len(info["columns"]),
            }
            for fname, info in files_info.items()
        ]
        m1, m2, m3 = st.columns(3)
        with m1:
            kpi_card("Random Seed", manifest.get("seed", "—"), "Deterministic reproducibility")
        with m2:
            kpi_card("Event Period", "Sep–Oct 2026", f"{manifest['event_period']['start'][:10]} to {manifest['event_period']['end'][:10]}")
        with m3:
            kpi_card("Review Period", "Nov 2026", "Strictly post-period labels", accent=INK_MUTED)
        st.dataframe(pd.DataFrame(f_rows), use_container_width=True, hide_index=True)
    except ApiError as exc:
        st.warning(f"Manifest unavailable: {exc.message}")

    # Ingestion runs history
    section_heading("Ingestion Run History", "IDEMPOTENT EXECUTION LOG")
    try:
        runs_resp = client.ingestion_runs()
        runs = runs_resp.get("items", [])
        if not runs:
            st.info("No ingestion runs recorded yet.")
        else:
            r_df = pd.DataFrame(
                [
                    {
                        "Run ID": r["run_id"],
                        "Status": r["status"].upper(),
                        "Triggered By": r["triggered_by"],
                        "Rows Processed": r["summary"].get("total_rows_processed", 0),
                        "Inserted": r["summary"].get("total_inserted", 0),
                        "Normalized": r["summary"].get("total_normalized", 0),
                        "Duplicates Skipped": r["summary"].get("duplicates_skipped", 0),
                        "Conflicts": r["summary"].get("conflicts_quarantined", 0),
                        "Quarantined": r["summary"].get("quarantined_records", 0),
                        "New Quarantined": r["summary"].get("quarantined_new", 0),
                        "Started At": r["started_at"],
                    }
                    for r in runs
                ]
            )
            st.dataframe(r_df, use_container_width=True, hide_index=True)

            latest = runs[0].get("summary", {})
            ds = latest.get("datasets", {})
            if ds:
                with st.expander(f"Per-Dataset Breakdown — Latest Run ({runs[0]['run_id']})", expanded=True):
                    ds_df = pd.DataFrame([{"Dataset": name, **stats} for name, stats in ds.items()])
                    st.dataframe(ds_df, use_container_width=True, hide_index=True)
    except ApiError as exc:
        st.error(f"Could not load ingestion runs: {exc.message}")

    # Quarantine Explorer (Admin-only enforced on backend!)
    section_heading("Quarantine Ledger", "ADMIN ONLY · TRACEABLE REJECTIONS")
    st.markdown(
        '<div class="rr-quarantine-band"><b>Quarantine Containment Zone:</b> '
        'Invalid or conflicting source rows are never silently discarded or forced into clean tables. '
        'Every rejected record retains its exact source file, row number, validation reason code, and raw payload.</div>',
        unsafe_allow_html=True,
    )
    try:
        q_overview = client.quarantine(limit=1)
        reason_data = q_overview.get("reason_breakdown", [])
        file_options = [""] + [f["source_file"] for f in q_overview.get("file_breakdown", [])]
        reason_options = [""] + [r["reason_code"] for r in reason_data]

        if reason_data:
            fig_q = px.bar(
                pd.DataFrame(reason_data),
                x="count",
                y="reason_code",
                orientation="h",
                color_discrete_sequence=[QUARANTINE],
            )
            fig_q.update_layout(yaxis={"categoryorder": "total ascending", "title": ""})
            apply_plotly_theme(fig_q, title="Quarantined Records by Validation Reason Code", height=320, xaxis_title="Records Quarantined", show_legend=False)
            st.plotly_chart(fig_q, use_container_width=True)

        fc1, fc2, fc3 = st.columns([2, 2, 2])
        sel_file = fc1.selectbox("Source File", options=file_options, format_func=lambda x: "All files" if x == "" else x)
        sel_reason = fc2.selectbox("Reason Code", options=reason_options, format_func=lambda x: "All reasons" if x == "" else x)
        search_txt = fc3.text_input("Search raw payload", placeholder="e.g. CUST-88 or TXN-NEGA")

        q_resp = client.quarantine(
            source_file=sel_file or None,
            reason_code=sel_reason or None,
            search=search_txt or None,
            limit=100,
        )
        items = q_resp.get("items", [])
        st.caption(f"Showing {len(items)} of {q_resp.get('total', 0)} quarantined records.")
        if items:
            q_df = pd.DataFrame(
                [
                    {
                        "ID": q["id"],
                        "Source File": q["source_file"],
                        "Row": q["source_row"],
                        "Reason Code": q["reason_code"],
                        "Description": q["reason_description"],
                        "Run ID": q["ingestion_run_id"],
                        "Raw Payload": str(q["raw_payload"]),
                    }
                    for q in items
                ]
            )
            st.dataframe(q_df, use_container_width=True, hide_index=True)
            with st.expander("Inspect Individual Quarantined Record Payload", expanded=False):
                pick_id = st.selectbox(
                    "Record ID",
                    options=[q["id"] for q in items],
                    format_func=lambda qid: next(f"#{q['id']} · {q['source_file']}:{q['source_row']} · {q['reason_code']}" for q in items if q["id"] == qid),
                )
                chosen = next((q for q in items if q["id"] == pick_id), None)
                if chosen:
                    st.caption(f"Reason: `{chosen['reason_code']}` — {chosen['reason_description']} (Run `{chosen['ingestion_run_id']}`)")
                    st.json(chosen["raw_payload"])
    except ApiError as exc:
        if exc.status_code == 403:
            st.warning(f"Access restricted by backend RBAC (HTTP 403): {exc.message}")
        else:
            st.error(f"Could not load quarantine records: {exc.message}")
