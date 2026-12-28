"""Sidebar navigation shell with live demo identity switcher and API health status."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.status import format_label
from app.ui.state import NAV_PAGES, apply_identity_switch


def render_sidebar(
    health: dict[str, Any] | None,
    demo_users: list[dict[str, Any]],
    api_error: RegIntelAPIError | None,
) -> str | None:
    """Render persistent navy sidebar, identity selector, and navigation rail.

    Returns the selected active demo `user_id`, or None if backend is unavailable.
    """
    with st.sidebar:
        st.markdown(
            '<div class="ri-brand">'
            '<div class="ri-brand-title">REGINTEL</div>'
            '<div class="ri-brand-sub">Regulatory Intelligence · V-TEKI</div>'
            '</div>',
            unsafe_allow_html=True,
        )

        # API health indicator
        if health and health.get("status") == "ok":
            fts = "FTS5 Active" if health.get("fts5_available") else "SQL Fallback"
            st.markdown(
                f'<div style="font-size:0.75rem;margin-bottom:0.5rem;">'
                f'<span class="ri-health-ok">● API Connected</span> · {html.escape(fts)}'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div style="font-size:0.75rem;margin-bottom:0.5rem;">'
                '<span class="ri-health-err">● API Unavailable</span>'
                '</div>',
                unsafe_allow_html=True,
            )

        st.markdown("---")
        st.markdown(
            '<div style="font-size:0.70rem;font-weight:700;letter-spacing:0.05em;'
            'text-transform:uppercase;color:#94A3B8;margin-bottom:0.25rem;">'
            'Demo Identity (Assessment Only)</div>',
            unsafe_allow_html=True,
        )

        selected_user_id: str | None = None
        if demo_users:
            options = {
                f"{u['display_name']} · {u['user_id']}": u["user_id"]
                for u in demo_users
            }
            labels = list(options.keys())
            current_uid = st.session_state.get("active_user_id")
            default_idx = 0
            for idx, lbl in enumerate(labels):
                if options[lbl] == current_uid:
                    default_idx = idx
                    break

            chosen_label = st.selectbox(
                "Active identity",
                options=labels,
                index=default_idx,
                label_visibility="collapsed",
                key="sidebar_identity_select",
            )
            selected_user_id = options[chosen_label]

            changed = apply_identity_switch(st.session_state, selected_user_id)
            if changed:
                st.rerun()

            active_user = next(
                (u for u in demo_users if u["user_id"] == selected_user_id),
                None,
            )
            if active_user:
                scope_str = ", ".join(
                    lvl.upper() for lvl in active_user.get("allowed_access_levels", [])
                )
                st.markdown(
                    f'<div class="ri-scope-box">'
                    f'<div><strong>{html.escape(active_user["user_id"])}</strong> · '
                    f'{html.escape(format_label(active_user["role"]))}</div>'
                    f'<div style="color:#94A3B8;margin-top:3px;">Scope: {html.escape(scope_str)}</div>'
                    f'<div style="color:#94A3B8;margin-top:3px;font-size:0.68rem;">'
                    f'Local assessment role switcher — not production auth.</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
        elif api_error:
            st.caption("Start FastAPI to load demo identities.")

        st.markdown("---")
        st.markdown(
            '<div style="font-size:0.70rem;font-weight:700;letter-spacing:0.05em;'
            'text-transform:uppercase;color:#94A3B8;margin-bottom:0.25rem;">'
            'Navigation</div>',
            unsafe_allow_html=True,
        )

        current_page = st.session_state.get("active_page", "Overview")
        radio_index = NAV_PAGES.index(current_page) if current_page in NAV_PAGES else None
        chosen_page = st.radio(
            "Navigation",
            options=list(NAV_PAGES),
            index=radio_index,
            label_visibility="collapsed",
            key="sidebar_nav_radio",
        )
        if chosen_page is not None and chosen_page != current_page:
            st.session_state["active_page"] = chosen_page
            st.rerun()

        st.markdown("---")
        api_url = RegIntelAPIClient().base_url
        st.markdown(
            f'<div style="font-size:0.68rem;color:#64748B;">'
            f'Backend: <code>{html.escape(api_url)}</code><br>'
            f'Product 02 · RegIntel v0.8'
            f'</div>',
            unsafe_allow_html=True,
        )

        return selected_user_id
