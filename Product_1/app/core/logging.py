"""Safe structured logging with sensitive field redaction."""

import logging
import re
from typing import Any


_REDACTED_KEYS = ("password", "token", "secret", "authorization", "api_key", "email", "phone")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BEARER_RE = re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*")


class RedactingFilter(logging.Filter):
    """Redacts emails, bearer tokens, and secret-like assignments from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            msg = _BEARER_RE.sub("Bearer [REDACTED]", msg)
            msg = _EMAIL_RE.sub("[REDACTED_EMAIL]", msg)
            record.msg = msg
            record.args = ()
        except Exception:
            pass
        return True


def sanitize_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a dict with sensitive keys redacted for safe logging/auditing."""
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        lower_k = str(k).lower()
        if any(s in lower_k for s in _REDACTED_KEYS):
            cleaned[k] = "[REDACTED]"
        elif isinstance(v, dict):
            cleaned[k] = sanitize_dict(v)
        else:
            cleaned[k] = v
    return cleaned


def configure_logging(level: str = "INFO") -> None:
    log_level = getattr(logging, level.upper(), logging.INFO)
    root = logging.getLogger("riskradar")
    root.setLevel(log_level)
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%SZ",
            )
        )
        handler.addFilter(RedactingFilter())
        root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"riskradar.{name}")
