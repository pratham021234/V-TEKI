"""Dataframe formatting helpers keeping operational tables compact and readable."""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.ui.components.status import format_label


def format_timestamp(value: str | None) -> str:
    if not value:
        return "—"
    return str(value).replace("T", " ").split(".")[0].rstrip("Z") + " UTC"


def documents_to_dataframe(items: list[dict[str, Any]]) -> pd.DataFrame:
    rows = [
        {
            "Document ID": d.get("document_id", ""),
            "Title": d.get("title", ""),
            "Type": format_label(d.get("document_type")),
            "Issuing Authority": d.get("issuing_authority", ""),
            "Version": d.get("version", ""),
            "Effective": d.get("effective_date", ""),
            "Access": str(d.get("access_level", "")).upper(),
        }
        for d in items
    ]
    return pd.DataFrame(rows)


def obligations_to_dataframe(items: list[dict[str, Any]]) -> pd.DataFrame:
    rows = [
        {
            "Obligation ID": o.get("obligation_id", ""),
            "Document": o.get("document_id", ""),
            "Section": o.get("section_ref", ""),
            "Type": format_label(o.get("obligation_type")),
            "Summary": (
                (o.get("normalized_summary", "")[:92] + "…")
                if len(o.get("normalized_summary", "")) > 92
                else o.get("normalized_summary", "")
            ),
            "Deadline": o.get("deadline_text") or "—",
            "Deadline Type": format_label(o.get("deadline_type")),
            "Confidence": f"{float(o.get('confidence', 0.0)):.2f} ({format_label(o.get('confidence_level'))})",
            "Status": format_label(o.get("review_status")),
            "Review Req": "Yes" if o.get("review_required") else "No",
        }
        for o in items
    ]
    return pd.DataFrame(rows)


def audit_logs_to_dataframe(items: list[dict[str, Any]]) -> pd.DataFrame:
    rows = [
        {
            "Event ID": evt.get("event_id", ""),
            "User": evt.get("user_id") or "—",
            "Role": format_label(evt.get("role")),
            "Action": evt.get("action", ""),
            "Resource": evt.get("resource", ""),
            "Status": format_label(evt.get("status")),
            "Timestamp": format_timestamp(evt.get("created_at")),
        }
        for evt in items
    ]
    return pd.DataFrame(rows)
