"""Screen 3C — Technical Policy Library rule sheets loaded from GET /api/policies."""

from __future__ import annotations

import html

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


def render_policies_page(client: DataSentinelAPIClient) -> None:
    """Render configured YAML governance policies as cleanroom technical rule sheets."""
    render_page_header(
        "The Triage Desk · Rule Specifications",
        "Policy Library",
        "Read-only YAML rule specifications loaded dynamically by the backend. Policy definitions remain strictly separate from findings and human decisions.",
    )

    render_callout(
        "Governance separation: (1) Policy Definition declares a rule in data/policies.yaml; (2) Finding records an automated trigger; (3) Human Review records an accountable decision."
    )

    try:
        policies = client.list_policies()
    except APIError as exc:
        render_api_error(exc.message)
        return

    if not policies:
        render_empty_state("No policies configured", "Verify data/policies.yaml on the backend.")
        return

    render_section_title(f"Configured Rules ({len(policies)})")
    for p in policies:
        state_badge = badge_html("ENABLED" if p["enabled"] else "DISABLED")
        st.markdown(
            f"""
            <div class="ds-card" style="padding:0.85rem 1.05rem;">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                    <span>
                        <code style="font-weight:600;color:#0B1F23;">{html.escape(p['policy_id'])}</code>
                        &nbsp; <strong style="color:#0B1F23;">{html.escape(p['name'])}</strong>
                    </span>
                    <span>{badge_html(p['severity'])} &nbsp; {badge_html(p['scope'].upper())} &nbsp; {state_badge}</span>
                </div>
                <div style="font-size:0.84rem;color:#54686B;margin-top:0.42rem;">{html.escape(p['description'])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.expander(f"Rule sheet · {p['policy_id']} condition & recommendation"):
            st.markdown(f"**Recommendation:** {p['recommendation']}")
            st.json(p.get("condition", {}))

    st.caption(
        "Policy definitions are read-only in the UI. Edit `data/policies.yaml` under version control to update rules safely."
    )
