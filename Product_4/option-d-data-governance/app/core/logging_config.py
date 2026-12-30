"""Sensitive-data-safe logging configuration and redaction filter."""

from __future__ import annotations

import logging
import re

from app.core.config import get_settings

# Defense-in-depth redaction patterns so accidental raw values never land in logs.
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+\d{1,3}[\s\-]?)?(?:\(?\d{2,4}\)?[\s\-]?)\d{3,4}[\s\-]?\d{3,4}(?!\w)")
_LONG_DIGIT_RE = re.compile(r"(?<!\d)\d{13,19}(?!\d)")

_FILTER_NAME = "datasentinel_sensitive_data_filter"


def redact_sensitive_text(text: str) -> str:
    """Redact email addresses, phone-like strings, and long numeric identifiers."""
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    redacted = _LONG_DIGIT_RE.sub("[REDACTED_ID]", redacted)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    return redacted


class SensitiveDataFilter(logging.Filter):
    """Logging filter that scrubs potential PII patterns before emission."""

    name = _FILTER_NAME

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        safe_message = redact_sensitive_text(rendered)
        if safe_message != rendered:
            record.msg = safe_message
            record.args = ()
        return True


def configure_logging(log_level: str | None = None) -> None:
    """Configure application logging with sensitive-data-safe defaults."""
    level_name = (log_level or get_settings().log_level).upper()
    level = getattr(logging, level_name, logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )
        root_logger.addHandler(handler)

    for handler in root_logger.handlers:
        handler.setLevel(level)
        if not any(isinstance(flt, SensitiveDataFilter) for flt in handler.filters):
            handler.addFilter(SensitiveDataFilter())
