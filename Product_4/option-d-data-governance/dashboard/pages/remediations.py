"""Screen 4A — Remediation Workspace tracker (never modifies source CSV files)."""

from __future__ import annotations

import html
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from dashboard.api_client import APIError, DataSentinelAPIClient
from dashboard.components.ui import (
    badge_html,
    render_api_error,
    render_callout,
    render_empty_state,
    render_page_header,
    render_section_title,
)
from dashboard.utils.formatting import format_timestamp, is_overdue

_REMEDIATION_TRANSITIONS: dict[str, list[str]] = {
    "OPEN": ["OPEN", "IN_PROGRESS", "COMPLETED", "CANCELLED"],
    "IN_PROGRESS": ["IN_PROGRESS", "COMPLETED", "CANCELLED"],
}


def render_remediations_page(
    client: DataSentinelAPIClient,
    *,
    scope_source_id: str | None = None,
) -> None:
    """Render compact Cleanroom remediation tracker, creation, and status transitions."""
    render_page_header(
        "Audit & Remediation Ledger · Workspace 04",
        "Remediation Workspace",
        "Assign and track governance follow-up actions linked to findings, enforce completion notes, and monitor overdue work.",
    )

    render_callout(
        "Remediation tracking does not directly modify, redact, or delete source data. All registered CSV files remain strictly read-only.",
        warning=True,
    )

    tab_list, tab_new = st.tabs(["Remediation Tracker & Updates", "Create Remediation Action"])

    try:
        remediations = client.list_remediations()
        findings = client.list_findings()
    except APIError as exc:
        render_api_error(exc.message)
        return

    finding_map = {f["finding_id"]: f for f in findings}

    with tab_list:
        if not remediations:
            render_empty_state("No remediation actions", "Create a remediation action from the 'Create Remediation Action' tab.")
        else:
            f1, f2, f3, f4, f5 = st.columns(5)
            with f1:
                st_f = st.selectbox("Status", ["All", "OPEN", "IN_PROGRESS", "COMPLETED", "CANCELLED"])
            with f2:
                pr_f = st.selectbox("Priority", ["All", "critical", "high", "medium", "low"])
            with f3:
                ow_f = st.selectbox("Owner", ["All"] + sorted({r["assigned_to"] for r in remediations}))
            with f4:
                src_list = ["All"] + sorted({finding_map[r["finding_id"]]["source_id"] for r in remediations if r["finding_id"] in finding_map})
                default_idx = src_list.index(scope_source_id) if scope_source_id in src_list else 0
                sr_f = st.selectbox("Source", src_list, index=default_idx)
            with f5:
                ov_f = st.selectbox("Overdue", ["All", "Yes", "No"])

            filtered = []
            for r in remediations:
                ov = is_overdue(r.get("due_date"), r["status"])
                src_id = finding_map.get(r["finding_id"], {}).get("source_id")
                if st_f != "All" and r["status"] != st_f:
                    continue
                if pr_f != "All" and r["priority"] != pr_f:
                    continue
                if ow_f != "All" and r["assigned_to"] != ow_f:
                    continue
                if sr_f != "All" and src_id != sr_f:
                    continue
                if ov_f == "Yes" and not ov:
                    continue
                if ov_f == "No" and ov:
                    continue
                filtered.append(r)

            if not filtered:
                render_empty_state("No matching remediations", "Adjust filters above.")
            else:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Remediation ID": r["remediation_id"],
                                "Finding": r["finding_id"],
                                "Source": finding_map.get(r["finding_id"], {}).get("source_id", "—"),
                                "Scope": finding_map.get(r["finding_id"], {}).get("column_scope", "—"),
                                "Action Type": r["action_type"],
                                "Owner": r["assigned_to"],
                                "Priority": r["priority"].upper(),
                                "Status": r["status"],
                                "Overdue": "Yes" if is_overdue(r.get("due_date"), r["status"]) else "No",
                                "Due Date": format_timestamp(r.get("due_date")),
                            }
                            for r in filtered
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )

                render_section_title("Remediation Detail & Update")
                opts = {f"{r['remediation_id']} — {r['action_type']} [{r['status']}]": r for r in filtered}
                sel = opts[st.selectbox("Select remediation action", list(opts.keys()))]
                rid = sel["remediation_id"]
                linked_f = finding_map.get(sel["finding_id"], {})

                st.markdown(
                    f"""
                    <div class="ds-card">
                        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                            <strong>{html.escape(sel['action_type'])} (<code>{html.escape(rid)}</code>)</strong>
                            <span>{badge_html(sel['priority'])} &nbsp; {badge_html(sel['status'])}</span>
                        </div>
                        <div style="font-size:0.82rem;color:#54686B;margin-top:0.45rem;">
                            <strong>Finding:</strong> <code>{html.escape(sel['finding_id'])}</code> &nbsp;|&nbsp;
                            <strong>Source/Scope:</strong> <code>{html.escape(linked_f.get('source_id', '—'))}.{html.escape(linked_f.get('column_scope', '—'))}</code> &nbsp;|&nbsp;
                            <strong>Owner:</strong> {html.escape(sel['assigned_to'])} &nbsp;|&nbsp;
                            <strong>Completed:</strong> <span class="ds-mono">{html.escape(format_timestamp(sel.get('completed_at')))}</span>
                        </div>
                        <div style="font-size:0.85rem;color:#0B1F23;margin-top:0.45rem;"><strong>Description:</strong> {html.escape(sel['description'])}</div>
                        <div style="font-size:0.84rem;color:#0F766E;margin-top:0.4rem;"><strong>Completion Notes:</strong> {html.escape(sel.get('completion_notes') or '—')}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                allowed_next = _REMEDIATION_TRANSITIONS.get(sel["status"], [])
                if not allowed_next:
                    st.info(f"Remediation `{rid}` is in terminal state **{sel['status']}** and cannot be transitioned further.")
                else:
                    with st.form(key=f"upd_rem_{rid}"):
                        next_status = st.selectbox("New Status", allowed_next)
                        upd_owner = st.text_input("Assigned Owner", value=sel["assigned_to"])
                        upd_priority = st.selectbox(
                            "Priority",
                            ["low", "medium", "high", "critical"],
                            index=["low", "medium", "high", "critical"].index(sel["priority"]),
                        )
                        notes = st.text_area(
                            "Completion Notes (required when marking COMPLETED)",
                            value=sel.get("completion_notes") or "",
                        )
                        confirm_upd = st.checkbox("Confirm remediation update")
                        if st.form_submit_button("Update Remediation", type="primary"):
                            if next_status == "COMPLETED" and not notes.strip():
                                st.warning("Completion notes are required when marking a remediation COMPLETED.")
                            elif not confirm_upd:
                                st.warning("Please confirm before submitting the update.")
                            else:
                                try:
                                    updated = client.update_remediation(
                                        rid,
                                        {
                                            "status": next_status,
                                            "assigned_to": upd_owner.strip(),
                                            "priority": upd_priority,
                                            "completion_notes": notes.strip() or None,
                                        },
                                    )
                                    st.success(f"Updated `{updated['remediation_id']}` to **{updated['status']}**.")
                                    st.rerun()
                                except APIError as exc:
                                    render_api_error(exc.message)

    with tab_new:
        eligible = [f for f in findings if f["status"] != "FALSE_POSITIVE"]
        if not eligible:
            render_empty_state("No eligible findings", "No open, confirmed, or resolved findings are available for remediation.")
        else:
            with st.form("create_remediation_form", clear_on_submit=True):
                f_opts = {
                    f"{f['finding_id']} — {f['policy_id']} ({f['source_id']} · {f['column_scope']}) [{f['status']}]": f["finding_id"]
                    for f in eligible
                }
                chosen_f = st.selectbox("Linked Finding *", list(f_opts.keys()))
                action_type = st.text_input("Action Type *", placeholder="e.g., ASSIGN_OWNER, ACCESS_CONTROL_REVIEW")
                assigned_to = st.text_input("Assigned Owner *", placeholder="e.g., HR Operations")
                priority = st.selectbox("Priority *", ["medium", "high", "low", "critical"])
                description = st.text_area("Action Description *")
                include_due = st.checkbox("Set optional due date", value=False)
                due_date_val = st.date_input("Due Date") if include_due else None
                confirm_create = st.checkbox("Confirm creation (does not alter source CSV files)")
                if st.form_submit_button("Create Remediation Action", type="primary"):
                    if not action_type.strip() or not assigned_to.strip() or not description.strip():
                        st.warning("Action Type, Assigned Owner, and Description are required.")
                    elif not confirm_create:
                        st.warning("Please confirm before creating the remediation action.")
                    else:
                        due_iso = (
                            datetime(due_date_val.year, due_date_val.month, due_date_val.day, 23, 59, 59, tzinfo=timezone.utc).isoformat()
                            if due_date_val is not None
                            else None
                        )
                        try:
                            created = client.create_remediation(
                                f_opts[chosen_f],
                                {
                                    "action_type": action_type.strip(),
                                    "assigned_to": assigned_to.strip(),
                                    "priority": priority,
                                    "description": description.strip(),
                                    "due_date": due_iso,
                                },
                            )
                            st.success(f"Created remediation `{created['remediation_id']}` (status: `{created['status']}`).")
                        except APIError as exc:
                            render_api_error(exc.message)
