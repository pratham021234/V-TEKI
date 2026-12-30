"""Screen 3A — Governance Findings ('The Triage Desk') 42/58 split-pane workspace."""

from __future__ import annotations

import html
from datetime import datetime, timezone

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
    render_review_history_list,
    render_section_title,
)
from dashboard.utils.formatting import format_timestamp

_QUICK_FILTERS: tuple[str, ...] = (
    "ALL",
    "OPEN",
    "HIGH SEVERITY",
    "UNCERTAIN",
    "CONFIRMED",
    "FALSE POSITIVE",
)

_DECISIONS_BY_STATUS: dict[str, list[str]] = {
    "OPEN": ["CONFIRMED", "FALSE_POSITIVE", "NEEDS_MORE_INFORMATION"],
    "CONFIRMED": ["FALSE_POSITIVE", "NEEDS_MORE_INFORMATION"],
}


def render_findings_page(
    client: DataSentinelAPIClient,
    *,
    scope_source_id: str | None = None,
) -> None:
    """Render the 42/58 split-pane Triage Desk using real finding, policy, and review APIs."""
    render_page_header(
        "The Triage Desk · Workspace 03",
        "Governance Findings & Review Centre",
        "Inspect automated policy indicators alongside real classification evidence, record accountable human decisions, and assign remediation actions.",
    )

    try:
        sources = client.list_sources()
        policies = client.list_policies()
        all_findings = client.list_findings()
        classifications = client.list_classifications()
    except APIError as exc:
        render_api_error(exc.message)
        return

    source_names = {s["source_id"]: s["source_name"] for s in sources}
    policy_map = {p["policy_id"]: p for p in policies}
    cls_by_id = {c["classification_id"]: c for c in classifications}

    # Policy evaluation controls (preserved completely)
    with st.expander("Evaluate Governance Policies"):
        render_callout(
            "Evaluating policies may create new findings, update evidence, or auto-resolve corrected findings. Dismissed FALSE_POSITIVE findings are suppressed unless evidence changes."
        )
        ec1, ec2 = st.columns(2)
        with ec1:
            if st.button("Evaluate All Sources", type="primary", width="stretch"):
                with st.spinner("Evaluating enabled YAML policies across all sources..."):
                    try:
                        res = client.evaluate_all_policies()
                        st.success(
                            f"Evaluated {res['sources_evaluated']} source(s) & {res['policies_evaluated']} policies: "
                            f"+{res['findings_created']} created, {res['findings_updated']} updated, "
                            f"{res['findings_resolved']} resolved, {res['overlapping_policies_suppressed']} overlap(s) suppressed, "
                            f"{res['active_findings_count']} active."
                        )
                        st.rerun()
                    except APIError as exc:
                        render_api_error(exc.message)
        with ec2:
            if sources:
                opts = {f"{s['source_id']} — {s['source_name']}": s["source_id"] for s in sources}
                chosen = st.selectbox("Single source", list(opts.keys()), label_visibility="collapsed")
                if st.button("Evaluate Selected Source", width="stretch"):
                    with st.spinner("Evaluating policies for selected source..."):
                        try:
                            res = client.evaluate_source_policies(opts[chosen])
                            st.success(
                                f"{opts[chosen]}: +{res['findings_created']} created, "
                                f"{res['findings_updated']} updated, {res['findings_resolved']} resolved, "
                                f"{res['active_findings_count']} active."
                            )
                            st.rerun()
                        except APIError as exc:
                            render_api_error(exc.message)

    # Top inline quick-filter rail with 2px Obsidian Teal active underline
    if "triage_quick_filter" not in st.session_state:
        st.session_state["triage_quick_filter"] = "ALL"

    with st.container(key="ds_triage_qfilters"):
        qf_cols = st.columns(len(_QUICK_FILTERS) + 1)
        for idx, qf in enumerate(_QUICK_FILTERS):
            with qf_cols[idx]:
                is_q_active = st.session_state["triage_quick_filter"] == qf
                if st.button(
                    qf,
                    key=f"qf_{qf}",
                    type="primary" if is_q_active else "secondary",
                    width="stretch",
                ):
                    st.session_state["triage_quick_filter"] = qf
                    st.rerun()

    # Granular dropdown filters (preserves original API-backed filtering)
    f1, f2, f3 = st.columns(3)
    with f1:
        pol_filter = st.selectbox("Policy", ["All"] + sorted(policy_map.keys()))
    with f2:
        src_list = ["All"] + sorted(source_names.keys())
        default_src_idx = src_list.index(scope_source_id) if scope_source_id in src_list else 0
        src_filter = st.selectbox("Source", src_list, index=default_src_idx)
    with f3:
        active_only = st.checkbox("Active findings only", value=False)

    # Filter findings faithfully without confusing automated status vs human review status
    qf_val = st.session_state["triage_quick_filter"]
    api_findings = client.list_findings(
        source_id=None if src_filter == "All" else src_filter,
        policy_id=None if pol_filter == "All" else pol_filter,
        active_only=active_only,
    )
    filtered = []
    for f in api_findings:
        if qf_val == "OPEN" and f["status"] != "OPEN":
            continue
        if qf_val == "HIGH SEVERITY" and f["severity"] not in {"high", "critical"}:
            continue
        if qf_val == "UNCERTAIN" and f["review_status"] != "NEEDS_MORE_INFORMATION":
            cls_match = cls_by_id.get(f.get("classification_id") or "")
            if not (cls_match and (cls_match.get("is_uncertain") or cls_match.get("requires_review"))):
                continue
        if qf_val == "CONFIRMED" and f["status"] != "CONFIRMED":
            continue
        if qf_val == "FALSE POSITIVE" and f["status"] != "FALSE_POSITIVE":
            continue
        filtered.append(f)

    if not filtered:
        render_empty_state("No findings match filter", "Adjust the Triage Desk filters or run policy evaluation.")
        return

    # Summary dataframe (keeps automated & human review columns clearly separated)
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Finding ID": f["finding_id"],
                    "Policy": f["policy_id"],
                    "Source": f["source_id"],
                    "Scope": f["column_scope"],
                    "Severity": f["severity"].upper(),
                    "Finding Status": f["status"],
                    "Review Status": f["review_status"],
                    "Created": format_timestamp(f["created_at"]),
                }
                for f in filtered
            ]
        ),
        width="stretch",
        hide_index=True,
    )

    # Split-pane Triage Desk: 42% Queue / 58% Evidence & Decision Sheet
    left_q, right_sheet = st.columns([0.42, 0.58], gap="large")

    valid_fids = [f["finding_id"] for f in filtered]
    if st.session_state.get("selected_finding_id") not in valid_fids:
        st.session_state["selected_finding_id"] = valid_fids[0]

    with left_q:
        render_section_title(f"Findings Queue ({len(filtered)})")
        for f in filtered:
            is_sel = f["finding_id"] == st.session_state["selected_finding_id"]
            sev_color = "#BE123C" if f["severity"] in {"high", "critical"} else ("#B45309" if f["severity"] == "medium" else "#475569")
            border_css = "1.5px solid #0B1F23" if is_sel else "1px solid #DCE4E4"
            st.markdown(
                f"""
                <div style="background:#FFFFFF;border:{border_css};border-left:3px solid {sev_color};border-radius:6px;padding:0.62rem 0.8rem;margin-bottom:0.3rem;">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:0.35rem;">
                        <span class="ds-mono" style="font-size:0.72rem;font-weight:700;color:#0B1F23;">{html.escape(f['policy_id'])} &middot; {html.escape(f['source_id'])}</span>
                        <span>{badge_html(f['severity'])}</span>
                    </div>
                    <div class="ds-mono" style="font-size:0.75rem;color:#54686B;margin-top:0.2rem;">
                        scope: {html.escape(f['column_scope'])}
                    </div>
                    <div style="margin-top:0.3rem;display:flex;gap:0.3rem;flex-wrap:wrap;">
                        {badge_html(f['status'])} {badge_html(f['review_status'])}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(
                "Inspecting" if is_sel else f"Inspect {f['finding_id']}",
                key=f"fq_{f['finding_id']}",
                type="primary" if is_sel else "secondary",
                width="stretch",
            ):
                st.session_state["selected_finding_id"] = f["finding_id"]
                st.rerun()

    selected = next(f for f in filtered if f["finding_id"] == st.session_state["selected_finding_id"])
    fid = selected["finding_id"]
    pol_def = policy_map.get(selected["policy_id"], {})
    linked_cls = cls_by_id.get(selected.get("classification_id") or "")

    with right_sheet:
        render_section_title("Evidence & Decision Sheet")
        st.markdown(
            f"""
            <div class="ds-card">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                    <strong style="font-size:1.05rem;color:#0B1F23;">{html.escape(selected['policy_id'])} — {html.escape(pol_def.get('name', selected['title']))}</strong>
                    <span>{badge_html(selected['severity'])} &nbsp; {badge_html(selected['status'])}</span>
                </div>
                <div class="ds-pill-row">
                    {evidence_pill_html(f"FINDING: {fid}")}
                    {evidence_pill_html(f"SOURCE: {selected['source_id']}")}
                    {evidence_pill_html(f"SCOPE: {selected['column_scope']}")}
                    {evidence_pill_html("RAW VALUES OMITTED", teal=True)}
                </div>
                <div style="font-size:0.8rem;color:#54686B;margin-top:0.3rem;">
                    <strong>Configured Policy Definition:</strong> {html.escape(pol_def.get('description', '—'))}
                </div>
                <div style="font-size:0.86rem;color:#0B1F23;margin-top:0.55rem;">
                    <strong>Automated Finding Assessment:</strong> {html.escape(selected['description'])}
                </div>
                <div style="font-size:0.84rem;color:#0F766E;margin-top:0.45rem;">
                    <strong>Recommendation:</strong> {html.escape(selected['recommendation'])}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Genuine classification rationale (no invented multi-axis scores!)
        if linked_cls:
            st.markdown(
                f"""
                <div class="ds-card" style="background:#F6F8F8;">
                    <div class="ds-mono" style="font-size:0.68rem;font-weight:600;color:#54686B;letter-spacing:0.06em;">
                        LINKED CLASSIFICATION EVIDENCE &middot; {html.escape(linked_cls['rule_id'])}
                    </div>
                    <div style="margin:0.3rem 0;">
                        {badge_html(linked_cls['detected_type'])} &nbsp;
                        {badge_html(linked_cls['sensitivity_level'])} &nbsp;
                        <span class="ds-mono ds-tabular" style="font-size:0.75rem;color:#0B1F23;">
                            Rule score: {linked_cls['confidence']:.0f}/100 ({html.escape(linked_cls['confidence_band'])})
                        </span>
                    </div>
                    <div style="font-size:0.82rem;color:#0B1F23;">{html.escape(linked_cls['rationale'])}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        dt_ev, dt_rev, dt_rem = st.tabs(["Evidence & History", "Human Decision", "Assign Remediation"])
        with dt_ev:
            with st.expander("Safe Finding Evidence JSON"):
                st.json(selected.get("evidence_summary", {}))
            render_section_title("Review History")
            try:
                render_review_history_list(client.list_finding_reviews(fid))
            except APIError as exc:
                render_api_error(exc.message)

        with dt_rev:
            render_callout(
                "Prototype notice: Reviewer identifiers are self-declared (no authentication implemented).",
                warning=True,
            )
            allowed = _DECISIONS_BY_STATUS.get(selected["status"], [])
            if not allowed:
                st.info(f"Finding `{fid}` is in terminal status **{selected['status']}**.")
            else:
                with st.form(key=f"td_rev_{fid}"):
                    decision = st.selectbox("Decision *", allowed)
                    reviewer = st.text_input("Reviewer Identifier * (self-declared)", placeholder="e.g., governance_analyst_01")
                    comment = st.text_area("Review Comment (optional, no raw PII)")
                    confirm = st.checkbox("Confirm permanent recording of this review decision.")
                    if st.form_submit_button("Submit Review Decision", type="primary"):
                        if not reviewer.strip():
                            st.warning("Reviewer Identifier is required.")
                        elif not confirm:
                            st.warning("Please confirm before submitting.")
                        else:
                            try:
                                res = client.submit_review(
                                    fid,
                                    {
                                        "decision": decision,
                                        "reviewer": reviewer.strip(),
                                        "comment": comment.strip() or None,
                                    },
                                )
                                st.success(
                                    f"Recorded `{res['review']['review_id']}`: **{res['review']['decision']}** "
                                    f"(finding status: `{res['finding']['status']}`)."
                                )
                                st.rerun()
                            except APIError as exc:
                                render_api_error(exc.message)

        with dt_rem:
            render_callout("Remediation tracking does not modify or delete source CSV data.", warning=True)
            if selected["status"] == "FALSE_POSITIVE":
                st.info("Remediation actions cannot be created for a dismissed FALSE_POSITIVE finding.")
            else:
                with st.form(key=f"td_rem_{fid}", clear_on_submit=True):
                    a_type = st.text_input("Action Type *", placeholder="e.g., ASSIGN_OWNER, ACCESS_CONTROL_REVIEW")
                    a_owner = st.text_input("Assigned Owner *")
                    a_prio = st.selectbox("Priority *", ["medium", "high", "low", "critical"])
                    a_desc = st.text_area("Description *")
                    include_due = st.checkbox("Set due date", value=False, key=f"td_due_chk_{fid}")
                    due_val = st.date_input("Due Date", key=f"td_due_val_{fid}") if include_due else None
                    confirm_rem = st.checkbox("Confirm remediation creation")
                    if st.form_submit_button("Create Remediation Action", type="primary"):
                        if not a_type.strip() or not a_owner.strip() or not a_desc.strip():
                            st.warning("Action Type, Assigned Owner, and Description are required.")
                        elif not confirm_rem:
                            st.warning("Please confirm before creating.")
                        else:
                            due_iso = (
                                datetime(due_val.year, due_val.month, due_val.day, 23, 59, 59, tzinfo=timezone.utc).isoformat()
                                if due_val is not None
                                else None
                            )
                            try:
                                created = client.create_remediation(
                                    fid,
                                    {
                                        "action_type": a_type.strip(),
                                        "assigned_to": a_owner.strip(),
                                        "priority": a_prio,
                                        "description": a_desc.strip(),
                                        "due_date": due_iso,
                                    },
                                )
                                st.success(f"Created remediation `{created['remediation_id']}` (status: `{created['status']}`).")
                            except APIError as exc:
                                render_api_error(exc.message)
            try:
                existing_rems = client.list_finding_remediations(fid)
                if existing_rems:
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "ID": r["remediation_id"],
                                    "Action": r["action_type"],
                                    "Owner": r["assigned_to"],
                                    "Priority": r["priority"].upper(),
                                    "Status": r["status"],
                                }
                                for r in existing_rems
                            ]
                        ),
                        width="stretch",
                        hide_index=True,
                    )
            except APIError as exc:
                render_api_error(exc.message)
