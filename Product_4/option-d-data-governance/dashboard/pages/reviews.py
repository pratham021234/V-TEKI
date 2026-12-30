"""Screen 3B — Human Reviews workspace separating automated findings from human judgment."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from dashboard.api_client import APIError, DataSentinelAPIClient
from dashboard.components.ui import (
    badge_html,
    render_api_error,
    render_callout,
    render_empty_state,
    render_page_header,
    render_review_history_list,
    render_section_title,
)

_DECISIONS_BY_STATUS: dict[str, list[str]] = {
    "OPEN": ["CONFIRMED", "FALSE_POSITIVE", "NEEDS_MORE_INFORMATION"],
    "CONFIRMED": ["FALSE_POSITIVE", "NEEDS_MORE_INFORMATION"],
}


def render_reviews_page(
    client: DataSentinelAPIClient,
    *,
    scope_source_id: str | None = None,
) -> None:
    """Render the accountable human-review queue with Cleanroom visual separation."""
    render_page_header(
        "The Triage Desk · Human Accountability",
        "Human Reviews",
        "Challenge, confirm, or request more information on automated policy findings. Prior review records are preserved immutably.",
    )

    render_callout(
        "Prototype notice: Reviewer identifiers are self-declared text values because user authentication is not implemented in this assessment build.",
        warning=True,
    )

    try:
        all_findings = client.list_findings()
        sources = client.list_sources()
    except APIError as exc:
        render_api_error(exc.message)
        return

    source_names = {s["source_id"]: s["source_name"] for s in sources}
    reviewable = [
        f for f in all_findings if f["status"] in {"OPEN", "CONFIRMED"} and f["is_active"]
    ]

    f1, f2, f3 = st.columns(3)
    with f1:
        sev_f = st.selectbox("Severity", ["All", "critical", "high", "medium", "low"])
    with f2:
        pol_f = st.selectbox("Policy", ["All"] + sorted({f["policy_id"] for f in all_findings}))
    with f3:
        src_list = ["All"] + sorted({f["source_id"] for f in all_findings})
        default_idx = src_list.index(scope_source_id) if scope_source_id in src_list else 0
        src_f = st.selectbox("Source", src_list, index=default_idx)

    show_all = st.checkbox("Include historical FALSE_POSITIVE / RESOLVED findings", value=False)
    pool = all_findings if show_all else reviewable
    filtered = [
        f for f in pool
        if (sev_f == "All" or f["severity"] == sev_f)
        and (pol_f == "All" or f["policy_id"] == pol_f)
        and (src_f == "All" or f["source_id"] == src_f)
    ]

    if not filtered:
        render_empty_state("No findings in queue", "No findings match the current review filters.")
        return

    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Finding ID": f["finding_id"],
                    "Policy": f["policy_id"],
                    "Source": f"{f['source_id']} ({source_names.get(f['source_id'], '')})",
                    "Scope": f["column_scope"],
                    "Severity": f["severity"].upper(),
                    "Finding Status": f["status"],
                    "Review State": f["review_status"],
                }
                for f in filtered
            ]
        ),
        width="stretch",
        hide_index=True,
    )

    render_section_title("Decision Sheet")
    opts = {f"{f['finding_id']} — {f['policy_id']} · {f['column_scope']} [{f['status']}]": f for f in filtered}
    selected = opts[st.selectbox("Select finding to review", list(opts.keys()))]
    fid = selected["finding_id"]

    left, right = st.columns([0.55, 0.45], gap="large")
    with left:
        st.markdown(
            f"""
            <div class="ds-card">
                <div class="ds-mono" style="font-size:0.68rem;font-weight:600;letter-spacing:0.07em;color:#54686B;">
                    AUTOMATED POLICY ASSESSMENT
                </div>
                <div style="display:flex;justify-content:space-between;align-items:center;margin-top:0.35rem;flex-wrap:wrap;gap:0.35rem;">
                    <strong>{html.escape(selected['title'])}</strong>
                    <span>{badge_html(selected['severity'])} &nbsp; {badge_html(selected['status'])}</span>
                </div>
                <div style="font-size:0.85rem;color:#0B1F23;margin-top:0.55rem;">{html.escape(selected['description'])}</div>
                <div style="font-size:0.82rem;color:#0F766E;margin-top:0.45rem;"><strong>Recommendation:</strong> {html.escape(selected['recommendation'])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        render_section_title("Existing Review History")
        try:
            render_review_history_list(client.list_finding_reviews(fid))
        except APIError as exc:
            render_api_error(exc.message)

    with right:
        st.markdown(
            """
            <div class="ds-card" style="border-top:2px solid #0F766E;padding:0.65rem 0.9rem;">
                <div class="ds-mono" style="font-size:0.68rem;font-weight:600;letter-spacing:0.07em;color:#0F766E;">
                    HUMAN REVIEW DECISION
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        allowed = _DECISIONS_BY_STATUS.get(selected["status"], [])
        if not allowed:
            st.info(
                f"Finding `{fid}` is currently in terminal review state **{selected['status']}** "
                "and cannot accept additional review transitions."
            )
        else:
            with st.form(key=f"review_form_{fid}"):
                decision = st.selectbox("Decision *", allowed)
                reviewer = st.text_input("Reviewer Identifier * (self-declared)", placeholder="e.g., governance_analyst_01")
                reason = st.text_input("Short Reason (optional, non-sensitive)")
                comment = st.text_area("Review Comment (optional, never paste raw PII)")
                confirm = st.checkbox("I confirm this review decision should be permanently logged in the audit trail.")
                if st.form_submit_button("Submit Review Decision", type="primary"):
                    if not reviewer.strip():
                        st.warning("Reviewer Identifier is required.")
                    elif not confirm:
                        st.warning("Please check the confirmation box before submitting.")
                    else:
                        try:
                            res = client.submit_review(
                                fid,
                                {
                                    "decision": decision,
                                    "reviewer": reviewer.strip(),
                                    "reason": reason.strip() or None,
                                    "comment": comment.strip() or None,
                                },
                            )
                            st.success(
                                f"Recorded review `{res['review']['review_id']}`: "
                                f"**{res['review']['decision']}** (new status: `{res['finding']['status']}`)."
                            )
                            st.rerun()
                        except APIError as exc:
                            render_api_error(exc.message)
