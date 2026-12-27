"""Deterministic normalization helpers for identifiers, enums, booleans, and UTC timestamps."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from dateutil import parser as date_parser


_ISO_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")
_ISO_SPACE_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DMY_TIME_RE = re.compile(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}$")
_DMY_DATE_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")


def normalize_id(value: Any) -> str:
    """Trim whitespace and normalize identifiers to uppercase."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    return re.sub(r"\s+", "-", text).upper()


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def normalize_enum(value: Any) -> str:
    """Trim, lowercase, and replace spaces/hyphens with underscores."""
    text = normalize_text(value).lower()
    text = re.sub(r"[\s\-]+", "_", text)
    return text


def normalize_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = normalize_text(value).lower()
    if text in {"true", "1", "yes", "y", "t"}:
        return True
    if text in {"false", "0", "no", "n", "f", ""}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def normalize_login_status(value: Any) -> str:
    token = normalize_enum(value)
    if token in {"success", "successful", "login_success", "ok", "passed"}:
        return "success"
    if token in {"failed", "fail", "failure", "login_failed", "denied", "invalid"}:
        return "failed"
    return token


def normalize_transaction_type(value: Any) -> str:
    token = normalize_enum(value)
    aliases = {
        "topup": "top_up",
        "top_up": "top_up",
        "wallet_purchase": "wallet_purchase",
        "purchase": "wallet_purchase",
        "transfer": "transfer",
        "withdrawal": "withdrawal",
        "withdraw": "withdrawal",
    }
    return aliases.get(token, token)


def normalize_timestamp_utc(value: Any) -> str:
    """Parse supported mixed timestamp formats and emit canonical UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`).

    Raises ValueError on empty, ambiguous garbage, or out-of-range dates.
    """
    raw = normalize_text(value)
    if not raw:
        raise ValueError("Timestamp is empty")

    dt: datetime
    if _DMY_TIME_RE.match(raw):
        dt = datetime.strptime(raw, "%d/%m/%Y %H:%M:%S").replace(tzinfo=timezone.utc)
    elif _DMY_DATE_RE.match(raw):
        dt = datetime.strptime(raw, "%d/%m/%Y").replace(tzinfo=timezone.utc)
    elif _DATE_ONLY_RE.match(raw):
        dt = datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    elif _ISO_SPACE_RE.match(raw):
        dt = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    elif _ISO_Z_RE.match(raw):
        dt = date_parser.isoparse(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt = dt.astimezone(timezone.utc)
    else:
        # Strict fallback only for standard ISO-like strings; reject obvious junk
        if not any(ch.isdigit() for ch in raw) or len(raw) < 8:
            raise ValueError(f"Unrecognized timestamp format: {raw!r}")
        dt = date_parser.isoparse(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt = dt.astimezone(timezone.utc)

    # Sanity bounds for assessment domain
    if dt.year < 2000 or dt.year > 2100:
        raise ValueError(f"Timestamp year out of valid range: {raw!r}")

    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_datetime(iso_str: str) -> datetime:
    """Parse canonical or supported UTC timestamp string into an aware UTC datetime."""
    canonical = normalize_timestamp_utc(iso_str)
    return datetime.strptime(canonical, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
