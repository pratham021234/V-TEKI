"""Consistent page header bar, KPI tile, and assessment notice helpers."""

from __future__ import annotations

import html

import streamlit as st

from app.ui.components.status import badge_html, format_label


def render_page_header(
    title: str,
    subtitle: str,
    identity: dict | None = None,
    *,
    show_demo_notice: bool = False,
) -> None:
    meta_html = ""
    if identity:
        display_name = html.escape(str(identity.get("display_name", "Unknown")))
        role_label = html.escape(format_label(str(identity.get("role", ""))))
        levels = " ".join(
            badge_html(lvl) for lvl in identity.get("allowed_access_levels", [])
        )
        meta_html = (
            f'<div class="ri-header-meta">'
            f'<div><strong>{display_name}</strong> · {role_label}</div>'
            f'<div style="margin-top:4px;">{levels}</div>'
            f'</div>'
        )

    st.markdown(
        f'<div class="ri-header">'
        f'<div><div class="ri-header-title">{html.escape(title)}</div>'
        f'<div class="ri-header-subtitle">{html.escape(subtitle)}</div></div>'
        f'{meta_html}'
        f'</div>',
        unsafe_allow_html=True,
    )

    if show_demo_notice:
        st.markdown(
            '<div class="ri-notice">'
            '<strong>Assessment Environment:</strong> All documents are fictional synthetic data. '
            'Identity selection uses the local demo header (<code>X-Demo-User-Id</code>) and is '
            'not production authentication. Not legal advice or a compliance certification.'
            '</div>',
            unsafe_allow_html=True,
        )


def render_kpi_tile(label: str, value: str | int, subtitle: str = "") -> None:
    sub_html = f'<div class="ri-kpi-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    st.markdown(
        f'<div class="ri-kpi">'
        f'<div class="ri-kpi-label">{html.escape(label)}</div>'
        f'<div class="ri-kpi-value">{html.escape(str(value))}</div>'
        f'{sub_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_api_error(message: str, *, status_code: int | None = None) -> None:
    prefix = f"HTTP {status_code}: " if status_code else ""
    st.error(f"{prefix}{message}")
