"""Security & Access section of View 5 — Security & Audit Ledger."""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error
from app.ui.components.status import badge_html, format_label
from app.ui.components.tables import audit_logs_to_dataframe


def render_security_panel(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
    demo_users: list[dict[str, Any]],
    health: dict[str, Any] | None,
) -> None:
    try:
        docs_resp = client.list_documents(limit=50)
        obls_resp = client.list_obligations(limit=200)
        denied_audit = client.list_audit_logs(status="denied", limit=20)
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    role_label = format_label(identity.get("role"))
    scope_str = ", ".join(lvl.upper() for lvl in identity.get("allowed_access_levels", []))
    search_mode = "SQLite FTS5" if (health and health.get("fts5_available")) else "SQL Fallback"

    # Security pipeline strip (strictly grounded in live API state)
    st.markdown('<div class="ci-section-label-strong">Enforcement Pipeline (Live State)</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="ci-pipeline">'
        f'<div class="ci-pipe-node"><div class="ci-pipe-num">01</div><div class="ci-pipe-label">IDENTITY</div><div class="ci-pipe-val"><span class="ci-mono">{html.escape(identity["user_id"])}</span><br>{html.escape(identity["display_name"])}</div></div>'
        f'<div class="ci-pipe-node"><div class="ci-pipe-num">02</div><div class="ci-pipe-label">AUTHORIZATION</div><div class="ci-pipe-val">{html.escape(role_label)}<br>Scope: {html.escape(scope_str)}</div></div>'
        f'<div class="ci-pipe-node"><div class="ci-pipe-num">03</div><div class="ci-pipe-label">DOCUMENT FILTER</div><div class="ci-pipe-val">{docs_resp.get("total", 0)} doc(s) · {obls_resp.get("total", 0)} obl(s)<br>SQL WHERE IN (...)</div></div>'
        f'<div class="ci-pipe-node"><div class="ci-pipe-num">04</div><div class="ci-pipe-label">RETRIEVAL</div><div class="ci-pipe-val">{html.escape(search_mode)}<br>Pre-filtered in SQL</div></div>'
        f'<div class="ci-pipe-node"><div class="ci-pipe-num">05</div><div class="ci-pipe-label">CITATION CHECK</div><div class="ci-pipe-val">11-check validator<br>Per Q&amp;A response</div></div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Role access matrix built strictly from backend `/api/v1/users/demo`
    st.markdown('<div class="ci-section-label-strong">Demo Role Access Matrix (Backend-Defined)</div>', unsafe_allow_html=True)
    matrix_rows = []
    for u in demo_users:
        levels = set(u.get("allowed_access_levels", []))
        is_current = u["user_id"] == identity.get("user_id")
        role_val = u.get("role", "")
        matrix_rows.append(
            {
                "User ID": u["user_id"] + (" (Active)" if is_current else ""),
                "Role": format_label(role_val),
                "PUBLIC": "Allow" if "public" in levels else "Deny",
                "INTERNAL": "Allow" if "internal" in levels else "Deny",
                "RESTRICTED": "Allow" if "restricted" in levels else "Deny",
                "Review Mutations": "Read-Only (403)" if role_val == "viewer" else "Authorized Scope",
            }
        )
    if matrix_rows:
        st.dataframe(pd.DataFrame(matrix_rows), use_container_width=True, hide_index=True)

    allowed_html = " ".join(badge_html(lvl) for lvl in identity.get("allowed_access_levels", []))
    st.markdown(
        f'<div class="ci-surface">'
        f'<div class="ci-section-label" style="margin-top:0;">Active Boundary Notice</div>'
        f'<div style="font-size:0.82rem;line-height:1.6;color:#0F172A;">'
        f'Active scope: {allowed_html}<br>'
        f'FastAPI resolves roles strictly from SQLite <code>users</code> via <code>X-Demo-User-Id</code>. '
        f'Switching identities in the top Clearance Rail purges all role-scoped selections, caches, highlight '
        f'targets, and prior Q&amp;A answers from session state. <em>(Local assessment role switcher — not production IAM.)</em>'
        f'</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="ci-section-label-strong">Authorized Denied &amp; Security Events</div>', unsafe_allow_html=True)
    denied_items = denied_audit.get("items", [])
    if denied_items:
        st.dataframe(audit_logs_to_dataframe(denied_items), use_container_width=True, hide_index=True)
    else:
        st.caption("No denied security events visible for this identity.")


def render_security_center(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
    demo_users: list[dict[str, Any]],
    health: dict[str, Any] | None,
) -> None:
    """Backward-compatible wrapper."""
    render_security_panel(client, identity, demo_users, health)
