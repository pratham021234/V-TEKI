"""Deterministic deadline and retention-duration extraction.

Rules enforced:
    - Exact original deadline phrase is preserved verbatim.
    - Relative durations are NEVER converted into invented calendar dates.
    - Business days, calendar days, and unqualified days are kept distinct.
    - Retention periods are distinguished from response/reporting deadlines.
    - Periodic review intervals are distinguished from one-off deadlines.
    - Ambiguous expressions (e.g. "as soon as reasonably practicable") are NEVER
      assigned fabricated durations; they return ``kind=AMBIGUOUS``,
      ``normalized=None``, and ``review_required=True``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from app.core.constants import DeadlineKind, DeadlineUnit
from app.schemas.obligation import AdditionalTimingExpression, NormalizedDeadline

_WORD_NUMBERS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

_MONTH_MAP: dict[str, int] = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

_NUM_WORD_ALT = "|".join(sorted(_WORD_NUMBERS.keys(), key=len, reverse=True))
_NUMBER_EXPR = rf"(?:\d+|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[-\s]+(?:one|two|three|four|five|six|seven|eight|nine))?|{_NUM_WORD_ALT})"
_UNIT_EXPR = r"(?:business\s+days?|calendar\s+days?|hours?|days?|weeks?|months?|years?)"
_MONTH_EXPR = "|".join(sorted(_MONTH_MAP.keys(), key=len, reverse=True))

_AMBIGUOUS_PATTERN = re.compile(
    r"\b("
    r"as\s+soon\s+as\s+(?:reasonably\s+)?practicable"
    r"|as\s+soon\s+as\s+possible"
    r"|without\s+undue\s+delay"
    r"|within\s+a\s+reasonable\s+(?:time|period)"
    r"|in\s+a\s+timely\s+manner"
    r"|promptly"
    r")\b",
    re.IGNORECASE,
)

_ABS_DATE_DMY_PATTERN = re.compile(
    rf"\b(?:no\s+later\s+than|on\s+or\s+before|by|before)\s+"
    rf"(?P<day>\d{{1,2}})\s+(?P<month>{_MONTH_EXPR})\s+(?P<year>\d{{4}})\b",
    re.IGNORECASE,
)

_ABS_DATE_MDY_PATTERN = re.compile(
    rf"\b(?:no\s+later\s+than|on\s+or\s+before|by|before)\s+"
    rf"(?P<month>{_MONTH_EXPR})\s+(?P<day>\d{{1,2}}),?\s+(?P<year>\d{{4}})\b",
    re.IGNORECASE,
)

_ABS_DATE_ISO_PATTERN = re.compile(
    r"\b(?:no\s+later\s+than|on\s+or\s+before|by|before)\s+"
    r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})\b",
    re.IGNORECASE,
)

_RETENTION_PATTERN = re.compile(
    rf"\b(?:"
    rf"for\s+a\s+minimum\s+(?:(?:period|duration)\s+)?of\s+(?P<num1>{_NUMBER_EXPR})\s+(?P<unit1>{_UNIT_EXPR})"
    rf"|for\s+at\s+least\s+(?P<num2>{_NUMBER_EXPR})\s+(?P<unit2>{_UNIT_EXPR})"
    rf"|at\s+least\s+(?P<num3>{_NUMBER_EXPR})\s+(?P<unit3>{_UNIT_EXPR})"
    rf"|minimum\s+(?:(?:period|duration)\s+of\s+|of\s+)?(?P<num4>{_NUMBER_EXPR})\s+(?P<unit4>{_UNIT_EXPR})"
    rf")\b",
    re.IGNORECASE,
)

_RESPONSE_PATTERN = re.compile(
    rf"\b(?:"
    rf"within\s+(?P<num1>{_NUMBER_EXPR})\s+(?P<unit1>{_UNIT_EXPR})"
    rf"|no\s+later\s+than\s+(?P<num2>{_NUMBER_EXPR})\s+(?P<unit2>{_UNIT_EXPR})"
    rf"|not\s+later\s+than\s+(?P<num3>{_NUMBER_EXPR})\s+(?P<unit3>{_UNIT_EXPR})"
    rf")\b",
    re.IGNORECASE,
)

_PERIODIC_NUM_PATTERN = re.compile(
    rf"\bevery\s+(?P<num>{_NUMBER_EXPR})\s+(?P<unit>{_UNIT_EXPR})\b",
    re.IGNORECASE,
)

_PERIODIC_WORD_PATTERN = re.compile(
    r"\b(at\s+least\s+annually|semi-?annually|annually|quarterly|monthly|weekly)\b",
    re.IGNORECASE,
)

_GENERIC_FOR_DURATION_PATTERN = re.compile(
    rf"\bfor\s+(?P<num>{_NUMBER_EXPR})\s+(?P<unit>{_UNIT_EXPR})\b",
    re.IGNORECASE,
)

_RETENTION_CONTEXT_KEYWORDS = re.compile(
    r"\b(retain\w*|retention|maintain\w*|preserv\w*|keep|store|storage|archiv\w*)\b",
    re.IGNORECASE,
)

_KIND_PRIORITY: dict[DeadlineKind, int] = {
    DeadlineKind.RESPONSE_DEADLINE: 1,
    DeadlineKind.MINIMUM_RETENTION: 2,
    DeadlineKind.ABSOLUTE_DATE: 3,
    DeadlineKind.AMBIGUOUS: 4,
    DeadlineKind.PERIODIC_INTERVAL: 5,
    DeadlineKind.DURATION: 6,
}

_PERIODIC_WORD_VALUES: dict[str, tuple[int, DeadlineUnit]] = {
    "weekly": (1, DeadlineUnit.WEEKS),
    "monthly": (1, DeadlineUnit.MONTHS),
    "quarterly": (3, DeadlineUnit.MONTHS),
    "semi-annually": (6, DeadlineUnit.MONTHS),
    "semiannually": (6, DeadlineUnit.MONTHS),
    "annually": (1, DeadlineUnit.YEARS),
}


@dataclass(frozen=True)
class DeadlineMatch:
    """Single timing expression matched inside a sentence."""

    start: int
    end: int
    deadline_text: str
    deadline_type: DeadlineKind
    deadline_normalized: NormalizedDeadline | None
    review_required: bool
    note: str | None = None


@dataclass(frozen=True)
class DeadlineExtractionResult:
    """Primary timing expression plus any additional non-overlapping matches."""

    primary: DeadlineMatch | None
    additional: list[AdditionalTimingExpression] = field(default_factory=list)
    total_matches: int = 0
    has_unqualified_days: bool = False
    has_ambiguous_timing: bool = False


def parse_number_token(token: str) -> int | None:
    """Convert digit strings or English number words to positive integers."""
    cleaned = token.strip().lower()
    if cleaned.isdigit():
        value = int(cleaned)
        return value if value >= 1 else None
    if cleaned in _WORD_NUMBERS:
        return _WORD_NUMBERS[cleaned]
    parts = re.split(r"[-\s]+", cleaned)
    if len(parts) == 2 and parts[0] in _WORD_NUMBERS and parts[1] in _WORD_NUMBERS:
        tens = _WORD_NUMBERS[parts[0]]
        ones = _WORD_NUMBERS[parts[1]]
        if tens >= 20 and 1 <= ones <= 9:
            return tens + ones
    return None


def parse_unit_token(token: str) -> DeadlineUnit | None:
    """Normalize a duration unit while keeping business days distinct from calendar days."""
    normalized = re.sub(r"\s+", " ", token.strip().lower())
    if normalized in {"business day", "business days"}:
        return DeadlineUnit.BUSINESS_DAYS
    if normalized in {"calendar day", "calendar days"}:
        return DeadlineUnit.CALENDAR_DAYS
    if normalized in {"day", "days"}:
        return DeadlineUnit.DAYS
    if normalized in {"hour", "hours"}:
        return DeadlineUnit.HOURS
    if normalized in {"week", "weeks"}:
        return DeadlineUnit.WEEKS
    if normalized in {"month", "months"}:
        return DeadlineUnit.MONTHS
    if normalized in {"year", "years"}:
        return DeadlineUnit.YEARS
    return None


def _first_group(match: re.Match[str], *names: str) -> str | None:
    for name in names:
        value = match.group(name)
        if value is not None:
            return value
    return None


def _overlaps(span: tuple[int, int], used: list[tuple[int, int]]) -> bool:
    s, e = span
    return any(not (e <= u_s or s >= u_e) for u_s, u_e in used)


def extract_deadlines(sentence: str) -> DeadlineExtractionResult:
    """Extract and classify all timing expressions inside a single sentence."""
    if not sentence or not sentence.strip():
        return DeadlineExtractionResult(primary=None)

    matches: list[DeadlineMatch] = []
    used_spans: list[tuple[int, int]] = []
    has_retention_context = bool(_RETENTION_CONTEXT_KEYWORDS.search(sentence))

    def _register(item: DeadlineMatch) -> None:
        span = (item.start, item.end)
        if _overlaps(span, used_spans):
            return
        used_spans.append(span)
        matches.append(item)

    # 1. Explicit retention / minimum-duration expressions (longest/most specific first).
    for m in _RETENTION_PATTERN.finditer(sentence):
        num_tok = _first_group(m, "num1", "num2", "num3", "num4")
        unit_tok = _first_group(m, "unit1", "unit2", "unit3", "unit4")
        value = parse_number_token(num_tok) if num_tok else None
        unit = parse_unit_token(unit_tok) if unit_tok else None
        raw_phrase = sentence[m.start() : m.end()]
        if value is not None and unit is not None:
            kind = (
                DeadlineKind.MINIMUM_RETENTION
                if has_retention_context or "minimum" in raw_phrase.lower() or "for at least" in raw_phrase.lower()
                else DeadlineKind.DURATION
            )
            review = unit == DeadlineUnit.DAYS
            note = (
                "Unqualified 'days' unit does not specify business or calendar days."
                if review
                else None
            )
            _register(
                DeadlineMatch(
                    start=m.start(),
                    end=m.end(),
                    deadline_text=raw_phrase,
                    deadline_type=kind,
                    deadline_normalized=NormalizedDeadline(value=value, unit=unit, kind=kind),
                    review_required=review,
                    note=note,
                )
            )

    # 2. Absolute calendar dates.
    for pattern in (_ABS_DATE_DMY_PATTERN, _ABS_DATE_MDY_PATTERN, _ABS_DATE_ISO_PATTERN):
        for m in pattern.finditer(sentence):
            raw_phrase = sentence[m.start() : m.end()]
            year = int(m.group("year"))
            day = int(m.group("day"))
            month_raw = m.group("month").lower()
            month = int(month_raw) if month_raw.isdigit() else _MONTH_MAP.get(month_raw, 0)
            try:
                parsed_date = date(year, month, day)
                _register(
                    DeadlineMatch(
                        start=m.start(),
                        end=m.end(),
                        deadline_text=raw_phrase,
                        deadline_type=DeadlineKind.ABSOLUTE_DATE,
                        deadline_normalized=NormalizedDeadline(
                            date_iso=parsed_date,
                            kind=DeadlineKind.ABSOLUTE_DATE,
                        ),
                        review_required=False,
                    )
                )
            except ValueError:
                _register(
                    DeadlineMatch(
                        start=m.start(),
                        end=m.end(),
                        deadline_text=raw_phrase,
                        deadline_type=DeadlineKind.AMBIGUOUS,
                        deadline_normalized=None,
                        review_required=True,
                        note=f"Absolute date '{raw_phrase}' is not a valid calendar date.",
                    )
                )

    # 3. Response / reporting deadlines ("within 3 business days", "no later than 10 days").
    for m in _RESPONSE_PATTERN.finditer(sentence):
        num_tok = _first_group(m, "num1", "num2", "num3")
        unit_tok = _first_group(m, "unit1", "unit2", "unit3")
        value = parse_number_token(num_tok) if num_tok else None
        unit = parse_unit_token(unit_tok) if unit_tok else None
        raw_phrase = sentence[m.start() : m.end()]
        if value is not None and unit is not None:
            review = unit == DeadlineUnit.DAYS
            note = (
                "Unqualified 'days' unit does not specify business or calendar days."
                if review
                else None
            )
            _register(
                DeadlineMatch(
                    start=m.start(),
                    end=m.end(),
                    deadline_text=raw_phrase,
                    deadline_type=DeadlineKind.RESPONSE_DEADLINE,
                    deadline_normalized=NormalizedDeadline(
                        value=value,
                        unit=unit,
                        kind=DeadlineKind.RESPONSE_DEADLINE,
                    ),
                    review_required=review,
                    note=note,
                )
            )

    # 4. Ambiguous / unnormalizable timing expressions.
    for m in _AMBIGUOUS_PATTERN.finditer(sentence):
        raw_phrase = sentence[m.start() : m.end()]
        _register(
            DeadlineMatch(
                start=m.start(),
                end=m.end(),
                deadline_text=raw_phrase,
                deadline_type=DeadlineKind.AMBIGUOUS,
                deadline_normalized=None,
                review_required=True,
                note=(
                    f"Ambiguous timing expression '{raw_phrase}' cannot be reliably "
                    "normalized to a fixed duration or date."
                ),
            )
        )

    # 5. Periodic intervals ("every 90 calendar days", "every six months", "annually", "monthly").
    for m in _PERIODIC_NUM_PATTERN.finditer(sentence):
        value = parse_number_token(m.group("num"))
        unit = parse_unit_token(m.group("unit"))
        raw_phrase = sentence[m.start() : m.end()]
        if value is not None and unit is not None:
            review = unit == DeadlineUnit.DAYS
            note = (
                "Unqualified 'days' unit does not specify business or calendar days."
                if review
                else None
            )
            _register(
                DeadlineMatch(
                    start=m.start(),
                    end=m.end(),
                    deadline_text=raw_phrase,
                    deadline_type=DeadlineKind.PERIODIC_INTERVAL,
                    deadline_normalized=NormalizedDeadline(
                        value=value,
                        unit=unit,
                        kind=DeadlineKind.PERIODIC_INTERVAL,
                    ),
                    review_required=review,
                    note=note,
                )
            )

    for m in _PERIODIC_WORD_PATTERN.finditer(sentence):
        raw_phrase = sentence[m.start() : m.end()]
        key = re.sub(r"^at\s+least\s+", "", raw_phrase.strip().lower())
        pair = _PERIODIC_WORD_VALUES.get(key)
        if pair is not None:
            value, unit = pair
            _register(
                DeadlineMatch(
                    start=m.start(),
                    end=m.end(),
                    deadline_text=raw_phrase,
                    deadline_type=DeadlineKind.PERIODIC_INTERVAL,
                    deadline_normalized=NormalizedDeadline(
                        value=value,
                        unit=unit,
                        kind=DeadlineKind.PERIODIC_INTERVAL,
                    ),
                    review_required=False,
                )
            )

    # 6. Generic "for X unit" duration expressions (retention if retention context exists).
    for m in _GENERIC_FOR_DURATION_PATTERN.finditer(sentence):
        value = parse_number_token(m.group("num"))
        unit = parse_unit_token(m.group("unit"))
        raw_phrase = sentence[m.start() : m.end()]
        if value is not None and unit is not None:
            kind = (
                DeadlineKind.MINIMUM_RETENTION
                if has_retention_context
                else DeadlineKind.DURATION
            )
            review = unit == DeadlineUnit.DAYS
            note = (
                "Unqualified 'days' unit does not specify business or calendar days."
                if review
                else None
            )
            _register(
                DeadlineMatch(
                    start=m.start(),
                    end=m.end(),
                    deadline_text=raw_phrase,
                    deadline_type=kind,
                    deadline_normalized=NormalizedDeadline(value=value, unit=unit, kind=kind),
                    review_required=review,
                    note=note,
                )
            )

    if not matches:
        return DeadlineExtractionResult(primary=None)

    matches.sort(key=lambda item: (_KIND_PRIORITY[item.deadline_type], item.start))
    primary = matches[0]
    additional = [
        AdditionalTimingExpression(
            deadline_text=item.deadline_text,
            deadline_type=item.deadline_type,
            deadline_normalized=item.deadline_normalized,
        )
        for item in matches[1:]
    ]
    has_unqualified = any(
        item.deadline_normalized is not None and item.deadline_normalized.unit == DeadlineUnit.DAYS
        for item in matches
    )
    has_ambiguous = any(item.deadline_type == DeadlineKind.AMBIGUOUS for item in matches)
    return DeadlineExtractionResult(
        primary=primary,
        additional=additional,
        total_matches=len(matches),
        has_unqualified_days=has_unqualified,
        has_ambiguous_timing=has_ambiguous,
    )
