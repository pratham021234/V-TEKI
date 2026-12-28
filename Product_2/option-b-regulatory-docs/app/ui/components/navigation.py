"""Chancery & Ink global navigation shell: Top Clearance Rail + Floating Command Dock.

No permanent left sidebar. All role switching and navigation use native Streamlit
buttons calling the existing `apply_identity_switch` and `navigate_to` helpers.
"""

from __future__ import annotations

import html
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from app.ui.api_client import RegIntelAPIError
from app.ui.state import apply_identity_switch, navigate_to, normalize_page_name

_ROLE_LABELS: dict[str, str] = {
    "viewer": "VIEWER",
    "analyst": "ANALYST",
    "compliance_officer": "COMPLIANCE OFFICER",
}

_ROLE_ACCENT_HEX: dict[str, str] = {
    "viewer": "#047857",
    "analyst": "#1D4ED8",
    "compliance_officer": "#881337",
}


def render_clearance_rail(
    health: dict[str, Any] | None,
    demo_users: list[dict[str, Any]],
    api_error: RegIntelAPIError | None,
    *,
    accessible_doc_count: int | None = None,
) -> str | None:
    """Render slim horizontal top Clearance Rail with real demo role switchers and live scope."""
    selected_user_id: str | None = st.session_state.get("active_user_id")
    if demo_users:
        valid_ids = [u["user_id"] for u in demo_users]
        if selected_user_id not in valid_ids:
            # Preserve prior default selection behavior (first demo user).
            selected_user_id = valid_ids[0]
            st.session_state["active_user_id"] = selected_user_id

    active_user = next((u for u in demo_users if u["user_id"] == selected_user_id), None)
    active_role = str(active_user.get("role", "")) if active_user else ""
    accent_hex = _ROLE_ACCENT_HEX.get(active_role, "#B45309")

    # Subtle 2px top clearance rule keyed to active role color
    st.markdown(
        f"<style>.st-key-clearance_rail {{ border-top: 2.5px solid {accent_hex} !important; }}</style>",
        unsafe_allow_html=True,
    )

    with st.container(key="clearance_rail"):
        cols = st.columns([1.05, 0.68, 0.72, 1.38, 4.75, 0.98])
        with cols[0]:
            st.markdown(
                '<div class="ci-rail-brand"><span>§</span>REGINTEL</div>',
                unsafe_allow_html=True,
            )

        # Demo role switchers (strictly from backend `/api/v1/users/demo`)
        ordered_users = demo_users[:3]
        for idx, col in enumerate(cols[1:4]):
            with col:
                if idx < len(ordered_users):
                    u = ordered_users[idx]
                    uid = u["user_id"]
                    rlabel = _ROLE_LABELS.get(u["role"], u["role"].upper())
                    is_active = uid == selected_user_id
                    safe_key = uid.replace("-", "_")
                    with st.container(key=f"rail_role_{safe_key}"):
                        if st.button(
                            rlabel,
                            type="primary" if is_active else "secondary",
                            key=f"btn_role_{uid}",
                            use_container_width=True,
                            help=f"Switch demo identity to {u['display_name']} ({uid}) — assessment only",
                        ):
                            if apply_identity_switch(st.session_state, uid):
                                st.rerun()

        # Right side: real authorized scope derived strictly from API state
        with cols[4]:
            if health and health.get("status") == "ok" and active_user:
                scope_str = ", ".join(
                    lvl.upper() for lvl in active_user.get("allowed_access_levels", [])
                )
                doc_part = (
                    f"{accessible_doc_count} DOCS"
                    if accessible_doc_count is not None
                    else "SCOPE ACTIVE"
                )
                fts_part = "FTS5" if health.get("fts5_available") else "SQL FALLBACK"
                st.markdown(
                    f'<div class="ci-rail-scope">'
                    f'SCOPE: <strong>{html.escape(scope_str)}</strong>'
                    f'<span class="ci-rail-sep">·</span>{html.escape(doc_part)}'
                    f'<span class="ci-rail-sep">·</span>PRE-RETRIEVAL ({html.escape(fts_part)})'
                    f'<span class="ci-rail-sep">·</span><span class="ci-rail-dot-ok">● API OK</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            elif api_error:
                st.markdown(
                    '<div class="ci-rail-scope">'
                    '<span class="ci-rail-dot-err">● API UNAVAILABLE</span>'
                    '</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<div class="ci-rail-scope">INITIALIZING...</div>',
                    unsafe_allow_html=True,
                )

        with cols[5]:
            current_page = normalize_page_name(st.session_state.get("active_page", "Overview"))
            if st.button(
                "METHODOLOGY",
                type="primary" if current_page == "Methodology" else "secondary",
                key="rail_methodology_btn",
                use_container_width=True,
            ):
                navigate_to(st.session_state, "Methodology")
                st.rerun()

    # Brief clearance-transition notice immediately after role switch (non-blocking)
    if st.session_state.pop("clearance_transition", False) and active_user:
        scope_str = ", ".join(lvl.upper() for lvl in active_user.get("allowed_access_levels", []))
        st.toast(
            f"Clearance switched to {active_user['display_name']} ({scope_str}). Prior role-scoped state purged."
        )

    return selected_user_id


def render_command_dock() -> None:
    """Render floating bottom Command Dock with four lenses + grounded inquiry trigger."""
    current = normalize_page_name(st.session_state.get("active_page", "Overview"))
    # Map contextual detail view back to its parent dock lens for active underline.
    lens_active = "Register" if current == "Obligation Detail" else current

    with st.container(key="command_dock"):
        c1, c2, c3, c4, sep, c_ask = st.columns([1.05, 0.9, 1.05, 0.85, 0.14, 1.65])
        with c1:
            if st.button(
                "OVERVIEW",
                type="primary" if lens_active == "Overview" else "secondary",
                key="dock_nav_overview",
                use_container_width=True,
            ):
                navigate_to(st.session_state, "Overview")
                st.rerun()
        with c2:
            if st.button(
                "CODEX",
                type="primary" if lens_active == "Codex" else "secondary",
                key="dock_nav_codex",
                use_container_width=True,
            ):
                navigate_to(st.session_state, "Codex")
                st.rerun()
        with c3:
            if st.button(
                "REGISTER",
                type="primary" if lens_active == "Register" else "secondary",
                key="dock_nav_register",
                use_container_width=True,
            ):
                navigate_to(st.session_state, "Register")
                st.rerun()
        with c4:
            if st.button(
                "AUDIT",
                type="primary" if lens_active == "Audit" else "secondary",
                key="dock_nav_audit",
                use_container_width=True,
            ):
                navigate_to(st.session_state, "Audit")
                st.rerun()
        with sep:
            st.markdown('<div class="ci-dock-divider"></div>', unsafe_allow_html=True)
        with c_ask:
            with st.container(key="dock_ask_btn"):
                if st.button(
                    "ASK REGINTEL...",
                    key="dock_nav_ask",
                    use_container_width=True,
                    help="Open Grounded Research Brief (Ctrl+J / Cmd+J)",
                ):
                    navigate_to(st.session_state, "Regulatory Assistant")
                    st.rerun()

    # Optional progressive-enhancement keyboard shortcut (Ctrl+J / Cmd+J).
    # Strictly ignores presses inside INPUT / TEXTAREA / SELECT / contentEditable.
    components.html(
        """
        <script>
        (function() {
          try {
            const pdoc = window.parent.document;
            if (pdoc.__regintelShortcutBound) return;
            pdoc.__regintelShortcutBound = true;
            pdoc.addEventListener('keydown', function(e) {
              if (!((e.ctrlKey || e.metaKey) && (e.key === 'j' || e.key === 'J'))) return;
              const tag = (pdoc.activeElement && pdoc.activeElement.tagName) || '';
              if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' ||
                  (pdoc.activeElement && pdoc.activeElement.isContentEditable)) {
                return;
              }
              e.preventDefault();
              const btn = pdoc.querySelector('.st-key-dock_ask_btn button');
              if (btn) btn.click();
            });
          } catch (_err) {
            // Safe no-op if parent access is unavailable.
          }
        })();
        </script>
        """,
        height=0,
        width=0,
    )
