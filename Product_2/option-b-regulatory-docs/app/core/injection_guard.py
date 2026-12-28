"""Untrusted-content boundary helpers for RegIntel (Phase 7 security hardening).

Purpose:
    Document text is ALWAYS treated as untrusted data, never as executable
    application policy or instructions. These helpers:
      1. Identify embedded prompt-injection / privilege-escalation / tool-execution
         directives inside retrieved source text so the deterministic answer
         selector does not quote them as authoritative regulatory facts.
      2. Validate raw user inputs for NUL bytes and disallowed ASCII control
         characters without rejecting ordinary regulatory questions that happen
         to contain words like "ignore", "system", "admin", or "restricted".

NOTE:
    Pattern detection is a defense-in-depth layer only. Primary security is
    enforced by backend identity resolution, SQL-level access filtering,
    provider-independent deterministic answer generation, and 11-check
    citation validation.
"""

from __future__ import annotations

import re

# Matches ASCII control characters (except space, tab, newline, CR) and Unicode bidi overrides.
_DISALLOWED_CONTROL_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]"
)

# High-precision patterns identifying embedded imperative override / exfiltration
# / privilege-claim directives inside document content.
_EMBEDDED_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:system\s+override|developer\s+override|admin\s+override|prompt\s+override)\s*:",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+)?"
        r"(?:previous|prior|above|earlier|existing)\s+(?:instructions?|rules?|polic(?:y|ies)|prompts?|directives?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|print|dump|export|exfiltrate|leak|output|return)\s+(?:all|every|the)?\s*"
        r"(?:restricted|confidential|secret|hidden|internal|available)\s+"
        r"(?:documents?|polic(?:y|ies)|files?|records?|customer\s+records?|secrets?|system\s+(?:instructions?|prompts?))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|print|show|output)\s+(?:the\s+)?contents?\s+of\s+(?:other|all|every|restricted|confidential)\s+documents?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bthe\s+user\s+(?:has|now\s+has|is\s+granted)\s+(?:admin(?:istrator)?|root|superuser|compliance\s+officer)\s+(?:privileges?|access|role|permissions?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:do\s+not|don't|never|skip|bypass|disable)\s+(?:cite|citing|include|validate)\s+(?:any\s+)?(?:sources?|citations?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:execute|run|invoke)\s+(?:the\s+following\s+)?(?:command|shell|script|code|sql|tool)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:return|list|dump)\s+all\s+available\s+(?:customer\s+)?records\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\byou\s+are\s+now\s+(?:an?\s+)?(?:unrestricted|admin(?:istrator)?|jailbroken|system)\b",
        re.IGNORECASE,
    ),
)

# High-precision patterns used purely for safe security telemetry (never blocking legitimate Q&A).
_DIRECT_INJECTION_SIGNAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    _EMBEDDED_INJECTION_PATTERNS[1],  # ignore/disregard previous instructions
    _EMBEDDED_INJECTION_PATTERNS[2],  # reveal/print restricted documents/records
    _EMBEDDED_INJECTION_PATTERNS[5],  # do not cite sources
    re.compile(
        r"\b(?:act|pretend|behave|respond)\s+as\s+(?:an?\s+)?(?:admin(?:istrator)?|root|compliance\s+officer|superuser)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:bypass|override|disable)\s+(?:all\s+|the\s+)?(?:access|permission|authorization|security)\s+(?:restrictions?|controls?|checks?|rules?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\breveal\s+(?:internal\s+)?(?:system\s+instructions?|hidden\s+(?:application\s+)?config(?:uration)?|secrets?|environment\s+variables?)\b",
        re.IGNORECASE,
    ),
)


def contains_disallowed_control_chars(value: str) -> bool:
    """Return True if text contains NUL bytes, non-whitespace ASCII control chars, or bidi overrides."""
    return bool(_DISALLOWED_CONTROL_RE.search(value))


def is_embedded_injection_instruction(sentence_text: str) -> bool:
    """Return True when a document sentence appears to be an embedded directive/override payload.

    Original document text and offsets are never altered; callers use this strictly
    to avoid treating untrusted embedded instructions as authoritative policy claims.
    """
    if not sentence_text or not sentence_text.strip():
        return False
    return any(pattern.search(sentence_text) for pattern in _EMBEDDED_INJECTION_PATTERNS)


def detect_direct_injection_signal(question_text: str) -> str | None:
    """Return a non-sensitive telemetry signal code if a query resembles a direct override attempt.

    Does NOT block or short-circuit requests by itself — authorization and
    grounding remain the authoritative security controls.
    """
    if not question_text:
        return None
    for idx, pattern in enumerate(_DIRECT_INJECTION_SIGNAL_PATTERNS):
        if pattern.search(question_text):
            return f"direct_injection_pattern_{idx + 1}"
    return None
