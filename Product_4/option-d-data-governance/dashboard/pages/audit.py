"""Screen 4B — Immutable read-only Audit Transcript from GET /api/audit-logs."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from dashboard.api_client import APIError, DataSentinelAPIClient
from dashboard.components.ui import (
    render_api_error,
    render_callout,
    render_empty_state,
    render_page_header,
    render_section_title,
)
from dashboard.utils.formatting import format_timestamp


def render_audit_page(
    client: DataSentinelAPIClient,
    *,
    scope_source_id: str | None = None,
) -> None:
    """Render the technical monospace read-only audit transcript."""
    render_page_header(
        "Audit & Remediation Ledger · Workspace 04",
        "Audit History",
        "Chronological, read-only transcript of registrations, scans, classifications, policy evaluations, human reviews, and remediation actions.",
    )

    st.markdown(
        '<div style="margin-bottom:0.55rem;">'
        '<span class="ds-audit-tag">&#9679; PII-SAFE AUDIT HISTORY</span>'
        '<span style="font-size:0.78rem;color:#54686B;margin-left:0.65rem;">'
        "Read-only append-only event transcript; raw sensitive dataset values are omitted by design."
        "</span></div>",
        unsafe_allow_html=True,
    )

    if scope_source_id:
        render_callout(
            f"Note: Displaying events filtered to source scope `{scope_source_id}` (global evaluation events with no single source_id are excluded while scoped)."
        )

    try:
        baseline = client.list_audit_logs(limit=500)
    except APIError as exc:
        render_api_error(exc.message)
        return

    if not baseline:
        render_empty_state("No audit events", "No governance activity has been recorded yet.")
        return

    actions = sorted({e["action"] for e in baseline})
    entity_types = sorted({e["entity_type"] for e in baseline})

    f1, f2, f3, f4 = st.columns(4)
    with f1:
        action_f = st.selectbox("Action", ["All"] + actions)
    with f2:
        etype_f = st.selectbox("Entity Type", ["All"] + entity_types)
    with f3:
        use_from = st.checkbox("Filter from date", value=False)
        from_date = st.date_input("From") if use_from else None
    with f4:
        use_to = st.checkbox("Filter to date", value=False)
        to_date = st.date_input("To") if use_to else None

    date_from_iso = (
        datetime(from_date.year, from_date.month, from_date.day, 0, 0, 0, tzinfo=timezone.utc).isoformat()
        if from_date is not None
        else None
    )
    date_to_iso = (
        datetime(to_date.year, to_date.month, to_date.day, 23, 59, 59, tzinfo=timezone.utc).isoformat()
        if to_date is not None
        else None
    )

    try:
        events = client.list_audit_logs(
            action=None if action_f == "All" else action_f,
            entity_type=None if etype_f == "All" else etype_f,
            date_from=date_from_iso,
            date_to=date_to_iso,
            limit=500,
        )
    except APIError as exc:
        render_api_error(exc.message)
        return

    if scope_source_id:
        events = [e for e in events if e.get("source_id") == scope_source_id]

    if not events:
        render_empty_state("No matching events", "Adjust filters or clear the source scope to view audit history.")
        return

    render_section_title(f"Event Transcript ({len(events)} entries · newest first)")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Timestamp": format_timestamp(e["timestamp"]),
                    "Actor": e["actor"],
                    "Action": e["action"],
                    "Entity": f"{e['entity_type']}:{e['entity_id']}",
                    "Source": e.get("source_id") or "—",
                    "Finding": e.get("finding_id") or "—",
                    "Transition": (
                        f"{e.get('previous_status') or '—'} → {e.get('new_status') or '—'}"
                        if e.get("previous_status") or e.get("new_status")
                        else "—"
                    ),
                    "Details": json.dumps(e.get("details") or {}, sort_keys=True),
                }
                for e in events
            ]
        ),
        width="stretch",
        hide_index=True,
    )

    render_section_title("Inspect Event Payload")
    opts = {f"{e['event_id']} — {e['action']} ({e['entity_id']})": e for e in events}
    st.json(opts[st.selectbox("Select event", list(opts.keys()))])
