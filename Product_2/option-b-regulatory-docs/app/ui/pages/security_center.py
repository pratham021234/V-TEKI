"""Security & Access overview page demonstrating backend RBAC scope."""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_kpi_tile, render_page_header
from app.ui.components.status import badge_html, format_label
from app.ui.components.tables import audit_logs_to_dataframe


def render_security_center(
    client: RegIntelAPIClient,
    identity: dict[str, Any],
    demo_users: list[dict[str, Any]],
    health: dict[str, Any] | None,
) -> None:
    render_page_header(
        "Security & Access",
        "Active identity scope, backend authorization policy, and authorized security telemetry.",
        identity,
        show_demo_notice=True,
    )

    try:
        docs_resp = client.list_documents(limit=50)
        obls_resp = client.list_obligations(limit=200)
        denied_audit = client.list_audit_logs(status="denied", limit=20)
    except RegIntelAPIError as exc:
        render_api_error(exc.message, status_code=exc.status_code)
        return

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_tile("Active Role", format_label(identity.get("role")), identity.get("user_id", ""))
    with c2:
        render_kpi_tile("Accessible Docs", docs_resp.get("total", 0), "Filtered in SQL")
    with c3:
        render_kpi_tile("Accessible Obls", obls_resp.get("total", 0), "Parent doc enforced")
    with c4:
        render_kpi_tile(
            "Search Engine",
            "FTS5" if (health and health.get("fts5_available")) else "SQL",
            "Pre-retrieval filtered",
        )

    st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)

    # Role permission matrix built strictly from backend `/api/v1/users/demo`
    st.markdown('<div class="ri-section-heading">Demo Role Access Matrix (Backend-Defined)</div>', unsafe_allow_html=True)
    matrix_rows = []
    for u in demo_users:
        levels = set(u.get("allowed_access_levels", []))
        is_current = u["user_id"] == identity.get("user_id")
        matrix_rows.append(
            {
                "User ID": u["user_id"] + (" (Active)" if is_current else ""),
                "Display Name": u["display_name"],
                "Role": format_label(u["role"]),
                "PUBLIC": "Allow" if "public" in levels else "Deny",
                "INTERNAL": "Allow" if "internal" in levels else "Deny",
                "RESTRICTED": "Allow" if "restricted" in levels else "Deny",
            }
        )
    if matrix_rows:
        st.dataframe(pd.DataFrame(matrix_rows), use_container_width=True, hide_index=True)

    # Active authorization controls summary
    allowed_html = " ".join(badge_html(lvl) for lvl in identity.get("allowed_access_levels", []))
    st.markdown(
        f'<div class="ri-panel">'
        f'<div class="ri-panel-title">Active Enforcement Summary</div>'
        f'<div style="font-size:0.84rem;line-height:1.7;">'
        f'<strong>Active Identity:</strong> {html.escape(identity["display_name"])} '
        f'(<code>{html.escape(identity["user_id"])}</code>)<br>'
        f'<strong>Authorized Scope:</strong> {allowed_html}<br>'
        f'<strong>Enforcement Boundary:</strong> FastAPI resolves roles strictly from SQLite '
        f'<code>users</code> via <code>X-Demo-User-Id</code>. SQL queries apply '
        f'<code>documents.access_level IN (...)</code> before content reaches search ranking, '
        f'answer generation, or response serialization.<br>'
        f'<strong>Role Switching Hygiene:</strong> Switching identities in the sidebar immediately '
        f'clears all scoped selections, cached documents, obligations, and previous Q&A answers '
        f'from <code>st.session_state</code>.'
        f'</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="ri-section-heading">Authorized Denied / Security Audit Events</div>', unsafe_allow_html=True)
    denied_items = denied_audit.get("items", [])
    if denied_items:
        st.dataframe(
            audit_logs_to_dataframe(denied_items),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No denied security events visible for this identity.")
