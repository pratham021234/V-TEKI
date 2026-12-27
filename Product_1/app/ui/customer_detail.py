"""Customer Investigation — Forensic Dossier (primary analyst workspace)."""

from __future__ import annotations

import html

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import (
    ANOMALY,
    CATEGORY_COLORS,
    CRITICAL,
    HIGH,
    INK,
    INK_MUTED,
    LOW,
    apply_plotly_theme,
    badge_html,
    kpi_card,
    page_header,
    score_gauge_html,
    section_heading,
)


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val))


def render(client: RiskRadarClient) -> None:
    page_header(
        "Forensic Dossier",
        "Point-in-time risk explanation, additive rule evidence, chronological activity spine, device relationships, and accountable human decisions.",
        kicker="LENS 03 · CUSTOMER INVESTIGATION DOSSIER",
    )

    try:
        cust_list_resp = client.customers(limit=300)
        all_ids = [c["customer_id"] for c in cust_list_resp.get("items", [])]
    except ApiError as exc:
        st.error(f"Could not load customers: {exc.message}")
        return

    if not all_ids:
        st.warning("No customers found in the database. Run ingestion from the Data Quality center first.")
        return

    default_cid = st.session_state.get("selected_customer_id", all_ids[0])
    if default_cid not in all_ids:
        default_cid = all_ids[0]

    sel_col1, sel_col2, sel_col3 = st.columns([2.4, 2.6, 1.4])
    customer_id = sel_col1.selectbox(
        "Customer ID",
        options=all_ids,
        index=all_ids.index(default_cid),
    )
    st.session_state["selected_customer_id"] = customer_id

    as_of_value = sel_col2.text_input(
        "Point-in-Time Cutoff (UTC ISO-8601)",
        value=st.session_state.get("selected_as_of") or "2026-10-31T23:59:59Z",
        help="Events at or after this UTC timestamp are strictly excluded.",
    )
    recompute = sel_col3.button("Score As-Of", use_container_width=True)

    if recompute:
        try:
            client.score_customer(customer_id, as_of_value.strip())
            st.success(f"Scored {customer_id} as of {as_of_value.strip()}.")
        except ApiError as exc:
            st.error(f"Scoring failed: {exc.message}")

    try:
        profile = client.customer_detail(customer_id)
        risk_resp = client.customer_risk(customer_id, as_of=as_of_value.strip() or None)
        activity = client.customer_activity(customer_id, as_of=as_of_value.strip() or None)
        devices_resp = client.customer_devices(customer_id, as_of=as_of_value.strip() or None)
        cases_resp = client.investigations(customer_id=customer_id)
    except ApiError as exc:
        st.error(f"Failed loading customer investigation view: {exc.message}")
        return

    current = risk_resp["current"]
    history = risk_resp.get("history", [])
    cat = current["category"]
    cat_color = CATEGORY_COLORS.get(cat, INK)
    cases = cases_resp.get("items", [])
    case_status_str = cases[0]["status"].upper() if cases else "NO LEGACY CASE"

    # Physical Dossier Identity Masthead
    st.markdown(
        f'<div class="rr-dossier-head" style="border-left-color:{cat_color};">'
        f'  <div>'
        f'    <div class="rr-kpi-label">DOSSIER FILE · {_esc(current["method_version"])} · SNAPSHOT #{_esc(current.get("snapshot_id", "—"))}</div>'
        f'    <div style="display:flex;align-items:center;gap:0.85rem;margin-top:0.2rem;">'
        f'      <span class="rr-dossier-id">{_esc(customer_id)}</span>'
        f'      {badge_html(cat)}'
        f'      <span class="rr-mono" style="font-size:0.7rem;color:{INK_MUTED};border:1px solid #CBC6BA;padding:0.12rem 0.45rem;">{_esc(case_status_str)}</span>'
        f'    </div>'
        f'  </div>'
        f'  <div style="text-align:right;">'
        f'    <div class="rr-kpi-label">PRIORITIZATION INDEX (NOT PROBABILITY)</div>'
        f'    <div style="margin-top:0.15rem;">{score_gauge_html(current["score"], cat)}</div>'
        f'    <div class="rr-mono" style="font-size:0.69rem;color:{INK_MUTED};margin-top:0.22rem;">AS OF {_esc(current["as_of"])}</div>'
        f'  </div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Compact Metadata Strip
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        assess_label = current.get("assessment_status", "assessed").title()
        kpi_card("Assessment Coverage", assess_label, f"Feature snap #{current.get('feature_snapshot_id', '—')} · {current['feature_version']}")
    with k2:
        kpi_card("Eligible Activity", f"{activity['login_count'] + activity['transaction_count']}", f"{activity['login_count']} logins · {activity['transaction_count']} txns (< as_of)")
    with k3:
        kpi_card("Account Status", str(profile.get("account_status", "—")).upper(), f"Country: {profile.get('country', '—')}")
    with k4:
        lb_text = "Flagged (0 pts)" if profile["legacy_blocked"] else "Not Flagged"
        kpi_card("Legacy Blocked*", lb_text, "Unverified historical context", accent=INK_MUTED)

    if profile["legacy_blocked"]:
        st.markdown(
            '<div class="rr-warn"><b>Historical Context Notice:</b> This account carries <code>legacy_blocked=true</code>. '
            'This is an unverified operational flag from an older system — <b>not</b> confirmed fraud — and adds <b>0 points</b>.</div>',
            unsafe_allow_html=True,
        )

    tab_evidence, tab_timeline, tab_devices, tab_case = st.tabs(
        ["Explainable Score Breakdown", "Activity Timeline", "Device Relationships", "Investigation Decision"]
    )

    with tab_evidence:
        left, right = st.columns([1.28, 1.0])
        with left:
            section_heading("Additive Rule Contributions", "POSITIVE POINTS VS ZERO-POINT CONTEXT")
            reasons = current.get("reasons", [])
            if not reasons:
                if current.get("assessment_status") == "unassessed" or current["observation_status"] == "no_activity":
                    st.info("No events observed strictly before this cutoff (`unassessed` / `no_activity`). Score is 0 due to absence of observed activity, not proof of low risk.")
                else:
                    st.success("No risk rules triggered strictly before this cutoff.")
            else:
                contrib_df = pd.DataFrame([
                    {"Rule": f"{r.get('rule_id', r['code'])} · {r['label']}", "Points": r["points"]}
                    for r in reasons
                ])
                fig_c = px.bar(
                    contrib_df,
                    x="Points",
                    y="Rule",
                    orientation="h",
                    color_discrete_sequence=[cat_color],
                )
                fig_c.update_layout(
                    yaxis={"categoryorder": "total ascending", "title": ""},
                    xaxis={"range": [0, max(30, max(r["points"] for r in reasons) + 5)]},
                )
                apply_plotly_theme(fig_c, title="Triggered Rule Points (Capped at 100)", height=max(200, 48 * len(reasons) + 72), xaxis_title="Points", show_legend=False)
                st.plotly_chart(fig_c, use_container_width=True)

                for r in reasons:
                    rid = r.get("rule_id", r["code"])
                    with st.expander(f"+{r['points']:.0f} pts  ·  {rid}  —  {r['label']} ({r['code']})", expanded=True):
                        st.write(r["description"])
                        st.caption(
                            f"Severity: **{r['severity'].upper()}** · Observed: `{r.get('observed_value')}` · "
                            f"Threshold: `{r.get('threshold')}` · Window: `{r.get('observation_window', '')}`"
                        )
                        if r.get("next_verification_step"):
                            st.info(f"**Verify next:** {r['next_verification_step']}")
                        st.json(r.get("evidence", {}))

            # Clear separation of non-contributing context
            st.markdown(
                '<div class="rr-disclaimer"><b>Non-Contributing Context (0 pts):</b> '
                'Shared-device usage alone, <code>legacy_blocked</code> flags, missing/insufficient history, '
                'and post-period reviewed outcomes contribute <b>0 points</b> independently.</div>',
                unsafe_allow_html=True,
            )

        with right:
            section_heading("Point-in-Time Risk History", "IMMUTABLE SNAPSHOTS")
            if history:
                h_df = pd.DataFrame(history)
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=h_df["as_of"],
                        y=h_df["score"],
                        mode="lines+markers",
                        line=dict(color=ANOMALY, width=2.2),
                        marker=dict(size=7, line=dict(width=1, color="#FFFFFF")),
                        name="Risk Score",
                    )
                )
                fig.update_layout(yaxis={"range": [0, 105]})
                apply_plotly_theme(fig, title=None, height=250, xaxis_title="As-Of Cutoff (UTC)", yaxis_title="Score (0–100)", show_legend=False)
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No historical snapshots yet.")

            section_heading("Feature Vector", current.get("feature_version", ""))
            feats = current.get("features", {})
            if feats:
                f_df = pd.DataFrame([{"Feature": k, "Value": str(v)} for k, v in feats.items()])
                st.dataframe(f_df, use_container_width=True, hide_index=True, height=320)
            if current.get("missing_data_flags"):
                st.warning(f"Missing data flags: {', '.join(current['missing_data_flags'])}")

    with tab_timeline:
        section_heading(
            "Unified Activity Timeline",
            f"STRICTLY < {activity['as_of_filter']}",
        )
        timeline = activity.get("timeline", [])
        if not timeline:
            st.info("No eligible login or transaction events occurred strictly before this cutoff.")
        else:
            t_df = pd.DataFrame(timeline)
            fig_t = px.scatter(
                t_df,
                x="timestamp",
                y="kind",
                color="status",
                color_discrete_sequence=[LOW, CRITICAL, ANOMALY, HIGH, INK_MUTED],
                hover_data=["event_id", "device_id", "detail"],
            )
            apply_plotly_theme(fig_t, title=None, height=230, xaxis_title="Event Timestamp (UTC)", yaxis_title="")
            st.plotly_chart(fig_t, use_container_width=True)

            # Chronological forensic visual spine (most recent 30 visible directly; full ledger below)
            spine_items = []
            for row in timeline[:30]:
                st_lower = str(row.get("status", "")).lower()
                dot_color = CRITICAL if st_lower in ("failed", "declined", "blocked") else (LOW if st_lower in ("success", "completed") else ANOMALY)
                spine_items.append(
                    f'<div class="rr-spine-item">'
                    f'  <span class="rr-spine-dot" style="background:{dot_color};"></span>'
                    f'  <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:0.4rem;">'
                    f'    <span class="rr-mono" style="font-size:0.74rem;font-weight:700;color:{INK};">{_esc(str(row.get("kind", "")).upper())} · {_esc(row.get("event_id", ""))}</span>'
                    f'    <span class="rr-mono" style="font-size:0.7rem;color:{INK_MUTED};">{_esc(row.get("timestamp", ""))}</span>'
                    f'  </div>'
                    f'  <div style="font-size:0.8rem;color:{INK};margin-top:0.15rem;">{_esc(row.get("detail", ""))} '
                    f'  <span class="rr-mono" style="font-size:0.7rem;color:{INK_MUTED};">· DEVICE {_esc(row.get("device_id") or "—")} · STATUS {_esc(str(row.get("status", "")).upper())}</span></div>'
                    f'</div>'
                )
            st.markdown(f'<div class="rr-spine">{"".join(spine_items)}</div>', unsafe_allow_html=True)

            with st.expander(f"Complete Timeline Table ({len(timeline)} events)", expanded=False):
                display_cols = ["timestamp", "kind", "event_id", "device_id", "status", "detail"]
                st.dataframe(t_df[display_cols], use_container_width=True, hide_index=True)

    with tab_devices:
        section_heading("Known Devices & Shared-Account Context", "SHARED DEVICE ALONE = 0 PTS")
        devs = devices_resp.get("devices", [])
        if not devs:
            st.warning("No devices registered for this customer strictly prior to the cutoff (`missing_device_info`).")
        else:
            for d in devs:
                emu_tag = " · EMULATOR" if d["is_emulator"] else ""
                shared_cnt = d.get("shared_account_count", 0)
                shared_tag = f" · Shared with {shared_cnt} other account(s)" if shared_cnt else ""
                with st.expander(f"{d['device_id']} — {d['device_type']} ({d['device_fingerprint']}){emu_tag}{shared_tag}", expanded=bool(shared_cnt)):
                    st.markdown(
                        f'<div class="rr-mono" style="font-size:0.74rem;color:{INK_MUTED};margin-bottom:0.35rem;">'
                        f'FIRST SEEN: {_esc(d["first_seen_at"])} · LAST SEEN: {_esc(d["last_seen_at"])} · EMULATOR: {_esc(d["is_emulator"])}</div>',
                        unsafe_allow_html=True,
                    )
                    st.caption(d["interpretation"])
                    if d["shared_accounts"]:
                        st.dataframe(pd.DataFrame(d["shared_accounts"]), use_container_width=True, hide_index=True)

    with tab_case:
        st.markdown('<div class="rr-decision-header">INVESTIGATION DECISION &amp; CASE RECORD · HUMAN AUTHORITY REQUIRED</div>', unsafe_allow_html=True)
        if st.button("Open Full Enterprise Case in Case Management →", type="primary", use_container_width=True):
            st.session_state["case_prefill_customer_id"] = customer_id
            st.session_state["case_prefill_risk_snapshot_id"] = current["snapshot_id"]
            st.session_state["case_prefill_source_type"] = "CUSTOMER_INVESTIGATION"
            st.session_state["active_page"] = "Case Management"
            st.rerun()

        st.caption("Legacy `/api/v1/investigations` panel preserved below for backward compatibility.")
        user = st.session_state.get("user", {})

        if cases:
            active_case = cases[0]
            st.info(
                f"Case **#{active_case['id']}** · Status: **{active_case['status'].upper()}** · "
                f"Outcome: **{active_case['outcome'] or 'Pending'}** · Assigned to: **{active_case['assigned_to'] or 'Unassigned'}**"
            )
            with st.form(f"update_case_{active_case['id']}"):
                uc1, uc2, uc3 = st.columns(3)
                new_status = uc1.selectbox(
                    "Status",
                    options=["open", "under_review", "closed"],
                    index=["open", "under_review", "closed"].index(active_case["status"]),
                )
                outcome_opts = [None, "confirmed_fraud", "confirmed_legitimate", "inconclusive", "requires_follow_up"]
                cur_out_idx = outcome_opts.index(active_case["outcome"]) if active_case["outcome"] in outcome_opts else 0
                new_outcome = uc2.selectbox(
                    "Outcome",
                    options=outcome_opts,
                    index=cur_out_idx,
                    format_func=lambda x: "— Not decided —" if x is None else x.replace("_", " ").title(),
                )
                new_assignee = uc3.text_input("Assigned Analyst", value=active_case["assigned_to"] or user.get("username", "analyst"))
                new_notes = st.text_area("Analyst Notes", value=active_case["notes"] or "", height=110)
                if st.form_submit_button("Save Case Update", type="primary"):
                    try:
                        client.update_investigation(
                            active_case["id"],
                            {
                                "status": new_status,
                                "outcome": new_outcome,
                                "assigned_to": new_assignee,
                                "notes": new_notes,
                            },
                        )
                        st.success(f"Investigation #{active_case['id']} updated and logged to history.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(f"Update failed: {exc.message}")

            section_heading("Decision History", "APPEND-ONLY")
            try:
                hist_resp = client.investigation_history(active_case["id"])
                st.dataframe(pd.DataFrame(hist_resp.get("history", [])), use_container_width=True, hide_index=True)
            except ApiError as exc:
                st.error(exc.message)
        else:
            st.write("No legacy investigation case exists yet for this customer.")
            with st.form("create_case_form"):
                cc1, cc2, cc3 = st.columns(3)
                init_status = cc1.selectbox("Initial Status", options=["open", "under_review", "closed"])
                init_outcome = cc2.selectbox(
                    "Outcome (required if closing)",
                    options=[None, "confirmed_fraud", "confirmed_legitimate", "inconclusive", "requires_follow_up"],
                    format_func=lambda x: "— Pending —" if x is None else x.replace("_", " ").title(),
                )
                init_assignee = cc3.text_input("Assign To", value=user.get("username", "analyst"))
                init_notes = st.text_area("Investigation Notes", placeholder="Document observed evidence and rationale...", height=100)
                if st.form_submit_button("Open Investigation Case", type="primary"):
                    try:
                        created = client.create_investigation(
                            {
                                "customer_id": customer_id,
                                "risk_snapshot_id": current["snapshot_id"],
                                "status": init_status,
                                "outcome": init_outcome,
                                "assigned_to": init_assignee,
                                "notes": init_notes,
                            }
                        )
                        st.success(f"Opened Investigation #{created['id']} for {customer_id}.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(f"Could not create case: {exc.message}")

        # Show post-period reviewed outcomes strictly as separate read-only retrospective context
        reviews = profile.get("post_period_reviewed_outcomes", [])
        if reviews:
            with st.expander("Separate Retrospective Reviewed Outcomes (Post-Period — Read-Only)", expanded=False):
                st.markdown(
                    '<span class="rr-excluded-tag">EXCLUDED · POST-CUTOFF</span> '
                    '<span style="font-size:0.8rem;margin-left:0.4rem;">These synthetic reviews occurred AFTER the Oct 31 2026 event cutoff. They are NEVER used as scoring features.</span>',
                    unsafe_allow_html=True,
                )
                st.dataframe(pd.DataFrame(reviews), use_container_width=True, hide_index=True)
