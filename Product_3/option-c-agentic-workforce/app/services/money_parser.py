"""Deterministic Indonesian Rupiah (IDR) monetary parsing and validation service.

All arithmetic uses Python ``Decimal`` — binary floating-point numbers are
never used for monetary values.

Core safety rule:
    Never guess an ambiguous or malformed payment amount. When parsing cannot
    unambiguously establish a valid positive IDR amount within the database's
    ``Numeric(18, 2)`` range, return ``success=False``, ``normalized_amount=None``,
    and ``requires_human_review=True``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from enum import Enum

from pydantic import BaseModel, ConfigDict

SUPPORTED_CURRENCY = "IDR"
MAX_DB_AMOUNT = Decimal("9999999999999999.99")
_TWO_DP = Decimal("0.01")


class MoneyParseStatus(str, Enum):
    """Canonical outcome statuses for monetary normalization."""

    NORMALIZED = "NORMALIZED"
    AMBIGUOUS = "AMBIGUOUS"
    INVALID = "INVALID"
    MISSING = "MISSING"


class MoneyParseResult(BaseModel):
    """Structured result returned by ``parse_idr_amount``."""

    model_config = ConfigDict(extra="forbid")

    success: bool
    normalized_amount: Decimal | None = None
    currency: str | None = None
    original_amount_text: str | None = None
    parse_status: MoneyParseStatus
    error_code: str | None = None
    error_message: str | None = None
    requires_human_review: bool

    def to_summary_dict(self) -> dict[str, object]:
        """Serialize into a JSON-safe summary dictionary for ``extracted_data``."""
        return {
            "success": self.success,
            "status": self.parse_status.value,
            "parse_status": self.parse_status.value,
            "normalized_amount": (
                f"{self.normalized_amount:.2f}"
                if self.normalized_amount is not None
                else None
            ),
            "currency": self.currency,
            "original_amount_text": self.original_amount_text,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "requires_human_review": self.requires_human_review,
        }


_AMBIGUOUS_PHRASE_RE = re.compile(
    r"\b(?:"
    r"around|approx(?:imately)?|about|roughly|nearly|almost|"
    r"between|at\s+least|up\s+to|more\s+than|less\s+than|over|under|"
    r"estimate[d]?|est\.?|circa|maybe|probably|or"
    r")\b|~",
    re.IGNORECASE,
)

_SCALE_SUFFIX_RE = re.compile(
    r"\d\s*(?:million|billion|thousand|juta|miliar|ribu|jt|rb|mn|bn|mm|k|m|b)\b",
    re.IGNORECASE,
)

_RANGE_CONNECTOR_RE = re.compile(
    r"\d\s*(?:to|until|through|[-–—])\s*\d",
    re.IGNORECASE,
)

_SUPPORTED_MARKER_PREFIX_RE = re.compile(
    r"^(?P<marker>IDR|Rp\.?|Rupiah)(?=\s|\d|[-+(]|$)\s*",
    re.IGNORECASE,
)
_SUPPORTED_MARKER_SUFFIX_RE = re.compile(
    r"\s*(?P<marker>IDR|Rp\.?|Rupiah)$",
    re.IGNORECASE,
)

_UNSUPPORTED_CURRENCY_RE = re.compile(
    r"(?:US\$|S\$|A\$|HK\$|NZ\$|C\$|\$|€|£|¥|₹|"
    r"\b(?:USD|EUR|SGD|GBP|JPY|AUD|MYR|THB|CNY|RMB|INR|PHP|HKD|KRW|CHF|CAD|NZD)\b)",
    re.IGNORECASE,
)

_MALFORMED_MARKER_RE = re.compile(
    r"^(?:rp\.{2,}|rpp+\.?|idrr+|rp[/\\:]+|idr[/\\:]+|id|r)\s*[\d.,+\-]+",
    re.IGNORECASE,
)

_CONFLICTING_SEPARATORS_RE = re.compile(r"(?:\.\.|,,|\.,|,\.)")
_ALLOWED_NUM_CHARS_RE = re.compile(r"^[0-9., ]+$")
_STRICT_GROUP_DOT_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+$")
_STRICT_GROUP_COMMA_RE = re.compile(r"^\d{1,3}(?:,\d{3})+$")
_STRICT_GROUP_SPACE_RE = re.compile(r"^\d{1,3}(?: \d{3})+$")
_PURE_DIGITS_RE = re.compile(r"^\d+$")


def _failure(
    *,
    status: MoneyParseStatus,
    error_code: str,
    error_message: str,
    original_amount_text: str | None,
    currency: str | None = None,
) -> MoneyParseResult:
    return MoneyParseResult(
        success=False,
        normalized_amount=None,
        currency=currency,
        original_amount_text=original_amount_text,
        parse_status=status,
        error_code=error_code,
        error_message=error_message,
        requires_human_review=True,
    )


def _canonicalize_candidate_label(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip().lower())


def _parse_numeric_string(num_str: str, raw: str, currency: str) -> MoneyParseResult | Decimal:
    """Validate grouping and decimal rules strictly without stripping blindly."""
    if _CONFLICTING_SEPARATORS_RE.search(num_str):
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="CONFLICTING_SEPARATORS",
            error_message=f"Conflicting or repeated separators in amount '{raw}'.",
            original_amount_text=raw,
            currency=currency,
        )

    if not _ALLOWED_NUM_CHARS_RE.match(num_str):
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="INVALID_AMOUNT_FORMAT",
            error_message=f"Unsupported characters in amount '{raw}'.",
            original_amount_text=raw,
            currency=currency,
        )

    if num_str[0] in ".," or num_str[-1] in ".,":
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="INVALID_AMOUNT_FORMAT",
            error_message=f"Leading or trailing separator in amount '{raw}'.",
            original_amount_text=raw,
            currency=currency,
        )

    has_space = " " in num_str
    has_dot = "." in num_str
    has_comma = "," in num_str

    # Reject consecutive spaces inside numbers.
    if "  " in num_str:
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="INVALID_GROUPING",
            error_message=f"Malformed whitespace grouping in amount '{raw}'.",
            original_amount_text=raw,
            currency=currency,
        )

    int_part: str
    frac_part: str | None = None

    # Case 1: Space thousands grouping (e.g., "1 250 000", "1 250 000,50", "1 250 000.75").
    if has_space:
        if has_dot and has_comma:
            return _failure(
                status=MoneyParseStatus.INVALID,
                error_code="CONFLICTING_SEPARATORS",
                error_message=f"Conflicting space, dot, and comma separators in '{raw}'.",
                original_amount_text=raw,
                currency=currency,
            )
        if has_dot or has_comma:
            sep = "." if has_dot else ","
            if num_str.count(sep) > 1:
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="CONFLICTING_SEPARATORS",
                    error_message=f"Multiple '{sep}' separators combined with spaces in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            int_raw, frac_raw = num_str.split(sep, 1)
            if not _STRICT_GROUP_SPACE_RE.match(int_raw):
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_GROUPING",
                    error_message=f"Invalid space thousands grouping in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            if not frac_raw.isdigit() or len(frac_raw) > 2:
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_DECIMAL_PRECISION",
                    error_message=(
                        f"Invalid decimal precision in '{raw}'. "
                        "At most 2 fractional digits are supported."
                    ),
                    original_amount_text=raw,
                    currency=currency,
                )
            int_part = int_raw.replace(" ", "")
            frac_part = frac_raw
        else:
            if not _STRICT_GROUP_SPACE_RE.match(num_str):
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_GROUPING",
                    error_message=f"Invalid space thousands grouping in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            int_part = num_str.replace(" ", "")

    # Case 2: Both dot and comma present (e.g., "2.500.000,50" or "2,500,000.75").
    elif has_dot and has_comma:
        last_dot = num_str.rfind(".")
        last_comma = num_str.rfind(",")
        if last_comma > last_dot:
            # Indonesian / European style: dot thousands, comma decimal.
            if num_str.count(",") != 1:
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="CONFLICTING_SEPARATORS",
                    error_message=f"Multiple decimal commas in amount '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            int_raw, frac_raw = num_str.split(",", 1)
            if not _STRICT_GROUP_DOT_RE.match(int_raw):
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_GROUPING",
                    error_message=f"Invalid dot thousands grouping in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            int_part = int_raw.replace(".", "")
            frac_part = frac_raw
        else:
            # US / International style: comma thousands, dot decimal.
            if num_str.count(".") != 1:
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="CONFLICTING_SEPARATORS",
                    error_message=f"Multiple decimal dots in amount '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            int_raw, frac_raw = num_str.split(".", 1)
            if not _STRICT_GROUP_COMMA_RE.match(int_raw):
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_GROUPING",
                    error_message=f"Invalid comma thousands grouping in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            int_part = int_raw.replace(",", "")
            frac_part = frac_raw

        if not frac_part.isdigit() or len(frac_part) > 2:
            return _failure(
                status=MoneyParseStatus.INVALID,
                error_code="INVALID_DECIMAL_PRECISION",
                error_message=(
                    f"Invalid decimal precision in '{raw}'. "
                    "At most 2 fractional digits are supported."
                ),
                original_amount_text=raw,
                currency=currency,
            )

    # Case 3: Only dots present (e.g., "12.500.000", "850.000", "1500.50").
    elif has_dot:
        dot_count = num_str.count(".")
        if dot_count >= 2:
            if not _STRICT_GROUP_DOT_RE.match(num_str):
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_GROUPING",
                    error_message=f"Invalid dot thousands grouping in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            int_part = num_str.replace(".", "")
        else:
            left, right = num_str.split(".", 1)
            if len(right) in (1, 2) and left.isdigit():
                int_part = left
                frac_part = right
            elif len(right) == 3 and 1 <= len(left) <= 3 and left.isdigit():
                # Standard Indonesian single-dot thousands format (e.g., "Rp 850.000").
                int_part = f"{left}{right}"
            elif (len(right) >= 4 or (len(right) == 3 and len(left) >= 4)) and left.isdigit():
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_DECIMAL_PRECISION",
                    error_message=(
                        f"Invalid decimal precision or grouping in '{raw}'. "
                        "Use at most 2 fractional digits or valid 3-digit thousands grouping."
                    ),
                    original_amount_text=raw,
                    currency=currency,
                )
            else:
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_GROUPING",
                    error_message=f"Invalid dot grouping or precision in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )

    # Case 4: Only commas present (e.g., "4,750,000", "850,000", "1500,50").
    elif has_comma:
        comma_count = num_str.count(",")
        if comma_count >= 2:
            if not _STRICT_GROUP_COMMA_RE.match(num_str):
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_GROUPING",
                    error_message=f"Invalid comma thousands grouping in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )
            int_part = num_str.replace(",", "")
        else:
            left, right = num_str.split(",", 1)
            if len(right) in (1, 2) and left.isdigit():
                int_part = left
                frac_part = right
            elif len(right) == 3 and 1 <= len(left) <= 3 and left.isdigit():
                int_part = f"{left}{right}"
            elif (len(right) >= 4 or (len(right) == 3 and len(left) >= 4)) and left.isdigit():
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_DECIMAL_PRECISION",
                    error_message=(
                        f"Invalid decimal precision or grouping in '{raw}'. "
                        "Use at most 2 fractional digits or valid 3-digit thousands grouping."
                    ),
                    original_amount_text=raw,
                    currency=currency,
                )
            else:
                return _failure(
                    status=MoneyParseStatus.INVALID,
                    error_code="INVALID_GROUPING",
                    error_message=f"Invalid comma grouping or precision in '{raw}'.",
                    original_amount_text=raw,
                    currency=currency,
                )

    # Case 5: Pure integer digits (e.g., "12500000", "850000").
    else:
        if not _PURE_DIGITS_RE.match(num_str):
            return _failure(
                status=MoneyParseStatus.INVALID,
                error_code="INVALID_AMOUNT_FORMAT",
                error_message=f"Unrecognized numeric format in '{raw}'.",
                original_amount_text=raw,
                currency=currency,
            )
        int_part = num_str

    canonical = f"{int_part}.{frac_part}" if frac_part is not None else int_part
    try:
        return Decimal(canonical)
    except InvalidOperation:
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="INVALID_AMOUNT_FORMAT",
            error_message=f"Could not convert '{raw}' into a valid decimal amount.",
            original_amount_text=raw,
            currency=currency,
        )


def parse_idr_amount(
    amount_text: str | None,
    *,
    default_currency: str | None = None,
    candidate_amounts: Sequence[str] | None = None,
) -> MoneyParseResult:
    """Parse and validate an extracted invoice amount string into canonical IDR ``Decimal``.

    Parameters:
        amount_text: Raw extracted amount string (preserved verbatim in output).
        default_currency: Explicit currency context when ``amount_text`` omits a
            currency marker (e.g., ``"IDR"`` for plain integer amounts). Never
            guessed when ``None``.
        candidate_amounts: Optional list of all plausible amount substrings
            found in the invoice text. More than one distinct candidate is
            rejected as ``AMBIGUOUS`` (``MULTIPLE_AMOUNTS``).
    """
    # 1. Multiple plausible amounts check.
    if candidate_amounts:
        unique_candidates: list[str] = []
        seen: set[str] = set()
        for item in candidate_amounts:
            cleaned = (item or "").strip()
            if not cleaned:
                continue
            key = _canonicalize_candidate_label(cleaned)
            if key not in seen:
                seen.add(key)
                unique_candidates.append(cleaned)
        if len(unique_candidates) > 1:
            original_joined = amount_text if amount_text else " | ".join(unique_candidates)
            return _failure(
                status=MoneyParseStatus.AMBIGUOUS,
                error_code="MULTIPLE_AMOUNTS",
                error_message=(
                    "Multiple plausible payment amounts were found in the request "
                    f"({', '.join(unique_candidates)}). Please specify a single exact amount."
                ),
                original_amount_text=original_joined,
                currency=default_currency.upper() if default_currency else None,
            )

    # 2. Missing or empty amount check.
    if amount_text is None or not amount_text.strip():
        return _failure(
            status=MoneyParseStatus.MISSING,
            error_code="MISSING_AMOUNT",
            error_message="No invoice payment amount was found in the request.",
            original_amount_text=amount_text,
            currency=default_currency.upper() if default_currency else None,
        )

    raw = amount_text
    working = amount_text.strip()

    # 3. Unsupported foreign currencies (rejected explicitly, never treated as IDR).
    foreign_match = _UNSUPPORTED_CURRENCY_RE.search(working)
    if foreign_match:
        marker = foreign_match.group(0).upper()
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="UNSUPPORTED_CURRENCY",
            error_message=(
                f"Currency '{marker}' is not supported for IDR normalization. "
                "Only Indonesian Rupiah (IDR / Rp) is currently supported."
            ),
            original_amount_text=raw,
            currency=None,
        )

    # 4. Ambiguous phrasing, ranges, or shorthand scale suffixes (e.g., "1.2m", "around 5 million").
    if (
        _AMBIGUOUS_PHRASE_RE.search(working)
        or _SCALE_SUFFIX_RE.search(working)
        or _RANGE_CONNECTOR_RE.search(working)
    ):
        return _failure(
            status=MoneyParseStatus.AMBIGUOUS,
            error_code="AMBIGUOUS_AMOUNT",
            error_message=(
                f"Amount '{raw}' is ambiguous or approximate and cannot be "
                "normalized automatically. Please provide an exact numeric IDR amount."
            ),
            original_amount_text=raw,
            currency=SUPPORTED_CURRENCY
            if (
                _SUPPORTED_MARKER_PREFIX_RE.search(working)
                or _SUPPORTED_MARKER_SUFFIX_RE.search(working)
                or (default_currency and default_currency.upper() == SUPPORTED_CURRENCY)
            )
            else None,
        )

    # 5. Strip optional outer sign before checking currency marker (handles "-IDR 5,000").
    leading_negative = False
    if working.startswith("(") and working.endswith(")"):
        leading_negative = True
        working = working[1:-1].strip()
    elif working.startswith(("-", "−")):
        leading_negative = True
        working = working[1:].strip()

    # 6. Extract and validate currency marker.
    currency: str | None = None
    prefix_match = _SUPPORTED_MARKER_PREFIX_RE.match(working)
    if prefix_match:
        currency = SUPPORTED_CURRENCY
        num_str = working[prefix_match.end() :].strip()
    else:
        suffix_match = _SUPPORTED_MARKER_SUFFIX_RE.search(working)
        if suffix_match:
            currency = SUPPORTED_CURRENCY
            num_str = working[: suffix_match.start()].strip()
        elif _MALFORMED_MARKER_RE.match(working):
            return _failure(
                status=MoneyParseStatus.INVALID,
                error_code="MALFORMED_CURRENCY_MARKER",
                error_message=f"Malformed currency marker in amount '{raw}'. Use 'IDR' or 'Rp'.",
                original_amount_text=raw,
                currency=None,
            )
        else:
            num_str = working
            if default_currency:
                norm_default = default_currency.strip().upper().rstrip(".")
                if norm_default in {"IDR", "RP", "RUPIAH"}:
                    currency = SUPPORTED_CURRENCY
                else:
                    return _failure(
                        status=MoneyParseStatus.INVALID,
                        error_code="UNSUPPORTED_CURRENCY",
                        error_message=(
                            f"Currency '{norm_default}' is not supported for IDR normalization."
                        ),
                        original_amount_text=raw,
                        currency=norm_default,
                    )

    if currency is None:
        return _failure(
            status=MoneyParseStatus.AMBIGUOUS,
            error_code="MISSING_CURRENCY",
            error_message=(
                f"Currency cannot be established for amount '{raw}'. "
                "Please specify 'IDR' or 'Rp' explicitly."
            ),
            original_amount_text=raw,
            currency=None,
        )

    # 7. Validate inner negative / empty / malformed numeric body.
    if not num_str:
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="INVALID_AMOUNT_FORMAT",
            error_message=f"No numeric value found after currency marker in '{raw}'.",
            original_amount_text=raw,
            currency=currency,
        )

    if leading_negative or num_str.startswith(("-", "−")) or (
        num_str.startswith("(") and num_str.endswith(")")
    ):
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="NEGATIVE_AMOUNT",
            error_message=f"Invoice payment amount cannot be negative ('{raw}').",
            original_amount_text=raw,
            currency=currency,
        )

    if num_str.startswith("+"):
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="INVALID_AMOUNT_FORMAT",
            error_message=f"Explicit '+' sign is not permitted in invoice amount '{raw}'.",
            original_amount_text=raw,
            currency=currency,
        )

    # 8. Strict grouping & decimal validation.
    parsed = _parse_numeric_string(num_str, raw, currency)
    if isinstance(parsed, MoneyParseResult):
        return parsed

    # 9. Business range validation (positive, fits Numeric(18, 2)).
    if parsed < Decimal("0"):
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="NEGATIVE_AMOUNT",
            error_message=f"Invoice payment amount cannot be negative ('{raw}').",
            original_amount_text=raw,
            currency=currency,
        )

    if parsed == Decimal("0"):
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="ZERO_AMOUNT",
            error_message=f"Invoice payment amount must be greater than zero ('{raw}').",
            original_amount_text=raw,
            currency=currency,
        )

    quantized = parsed.quantize(_TWO_DP)
    if quantized > MAX_DB_AMOUNT:
        return _failure(
            status=MoneyParseStatus.INVALID,
            error_code="AMOUNT_OVERFLOW",
            error_message=(
                f"Amount '{raw}' exceeds maximum supported precision (Numeric(18, 2))."
            ),
            original_amount_text=raw,
            currency=currency,
        )

    return MoneyParseResult(
        success=True,
        normalized_amount=quantized,
        currency=SUPPORTED_CURRENCY,
        original_amount_text=raw,
        parse_status=MoneyParseStatus.NORMALIZED,
        error_code=None,
        error_message=None,
        requires_human_review=False,
    )
