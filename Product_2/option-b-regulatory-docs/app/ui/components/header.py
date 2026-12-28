"""Editorial masthead, assessment disclaimer, and sanitized error helpers."""

from __future__ import annotations

import html

import streamlit as st

from app.ui.components.status import badge_html, format_label


def render_page_header(
    title: str,
    subtitle: str,
    identity: dict | None = None,
    *,
    kicker: str = "REGINTEL · CHANCERY & INK",
    show_demo_notice: bool = False,
) -> None:
    meta_html = ""
    if identity:
        user_id = html.escape(str(identity.get("user_id", "")))
        role_label = html.escape(format_label(str(identity.get("role", ""))))
        levels = " ".join(
            badge_html(lvl) for lvl in identity.get("allowed_access_levels", [])
        )
        meta_html = (
            f'<div class="ci-masthead-meta">'
            f'<div>{user_id} · {role_label}</div>'
            f'<div style="margin-top:4px;">{levels}</div>'
            f'</div>'
        )

    st.markdown(
        f'<div class="ci-masthead">'
        f'<div>'
        f'<div class="ci-kicker">{html.escape(kicker)}</div>'
        f'<h1 class="ci-title">{html.escape(title)}</h1>'
        f'<div class="ci-subtitle">{html.escape(subtitle)}</div>'
        f'</div>'
        f'{meta_html}'
        f'</div>',
        unsafe_allow_html=True,
    )

    if show_demo_notice:
        st.markdown(
            '<div class="ci-notice">'
            '<strong>Assessment Environment:</strong> Five fictional synthetic documents only. '
            'Identity selection uses local demo header <code>X-Demo-User-Id</code> — not production '
            'authentication, legal advice, or compliance certification.'
            '</div>',
            unsafe_allow_html=True,
        )


def render_kpi_tile(label: str, value: str | int, subtitle: str = "") -> None:
    """Compatibility helper rendering a flat Chancery & Ink metric cell."""
    sub_html = f'<div class="ci-metric-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    st.markdown(
        f'<div class="ci-surface" style="padding:0.75rem 0.9rem;margin-bottom:0.5rem;">'
        f'<div class="ci-metric-cap" style="margin-top:0;">{html.escape(label)}</div>'
        f'<div class="ci-metric-num" style="font-size:1.65rem;margin-top:0.15rem;">{html.escape(str(value))}</div>'
        f'{sub_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_api_error(message: str, *, status_code: int | None = None) -> None:
    prefix = f"HTTP {status_code} · " if status_code else ""
    st.error(f"{prefix}{message}")
