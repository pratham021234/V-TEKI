"""Deterministic structured field extraction for WorkFlowGuard (Stage 2).

IMPORTANT SCOPE NOTES:
- Invoice monetary normalization (parsing ``IDR 12.500.000`` vs ``Rp 4,750,000``
  into numeric values) is intentionally deferred to Stage 3. This module
  preserves the raw matched string in ``extracted_data["amount_text"]`` and
  leaves the database numeric ``amount`` column ``None``.
- Relative leave expressions (e.g., ``next Monday``, ``starting Monday``) are
  resolved deterministically via a controlled ``reference_date`` and
  ``reference_timezone`` (default: current UTC date). Those reference values
  are recorded in ``extracted_data`` for full auditability.
- Missing or invalid values are NEVER fabricated.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.core.states import RequestCategory
from app.schemas.request import (
    ClassificationResult,
    EquipmentExtractionData,
    ExtractionResult,
    InvoiceExtractionData,
    LeaveExtractionData,
    SystemAccessExtractionData,
    UnknownExtractionData,
)

DEFAULT_REFERENCE_TIMEZONE = "UTC"

_NUMBER_WORDS: dict[str, int] = {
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
}

_WEEKDAY_MAP: dict[str, int] = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}

_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_MONTH_NAMES_PATTERN = (
    r"(?:january|february|march|april|may|june|july|august|september|october|"
    r"november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)"
)

_KNOWN_SYSTEMS: tuple[tuple[str, str], ...] = (
    ("production database", "Production Database"),
    ("prod database", "Production Database"),
    ("production db", "Production Database"),
    ("prod db", "Production Database"),
    ("staging database", "Staging Database"),
    ("staging db", "Staging Database"),
    ("admin console", "Admin Console"),
    ("accounting system", "Accounting System"),
    ("salesforce", "Salesforce"),
    ("confluence", "Confluence"),
    ("bigquery", "BigQuery"),
    ("snowflake", "Snowflake"),
    ("github", "GitHub"),
    ("gitlab", "GitLab"),
    ("slack", "Slack"),
    ("jira", "Jira"),
    ("okta", "Okta"),
    ("hris", "HRIS"),
    ("crm", "CRM"),
    ("erp", "ERP"),
    ("sap", "SAP"),
    ("vpn", "VPN"),
    ("aws", "AWS"),
    ("gcp", "GCP"),
    ("azure", "Azure"),
    ("email", "Email"),
)

_ACCESS_STOP_WORDS = frozenset(
    {
        "immediately",
        "asap",
        "urgently",
        "urgent",
        "please",
        "now",
        "today",
        "tomorrow",
        "soon",
        "right",
        "my",
        "the",
        "a",
        "an",
        "me",
        "to",
        "for",
        "on",
        "with",
        "admin",
        "administrator",
        "root",
        "superuser",
        "read",
        "only",
        "write",
    }
)

_EQUIPMENT_TYPES: tuple[tuple[str, str], ...] = (
    ("docking station", "docking station"),
    ("external monitor", "external monitor"),
    ("second monitor", "second monitor"),
    ("office chair", "office chair"),
    ("standing desk", "standing desk"),
    ("workstation", "workstation"),
    ("macbook", "macbook"),
    ("notebook", "notebook"),
    ("keyboard", "keyboard"),
    ("monitor", "monitor"),
    ("headset", "headset"),
    ("webcam", "webcam"),
    ("desktop", "desktop"),
    ("printer", "printer"),
    ("scanner", "scanner"),
    ("charger", "charger"),
    ("adapter", "adapter"),
    ("laptop", "laptop"),
    ("tablet", "tablet"),
    ("mouse", "mouse"),
    ("phone", "phone"),
    ("chair", "chair"),
    ("desk", "desk"),
)


def _resolve_reference_date(
    reference_date: date | None,
    reference_tz: str,
) -> tuple[date, str]:
    if reference_date is not None:
        return reference_date, reference_tz
    try:
        tz = ZoneInfo(reference_tz)
    except Exception:
        tz = timezone.utc
        reference_tz = DEFAULT_REFERENCE_TIMEZONE
    return datetime.now(tz).date(), reference_tz


_AMBIGUOUS_AMOUNT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:between|from)\s+(?:(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD)\s*)?\d[\d.,]*\s+"
        r"(?:and|to)\s+(?:(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD)\s*)?\d[\d.,]*"
        r"(?:\s*(?:million|billion|thousand|juta|miliar|ribu|jt|rb|mn|bn|mm|k|m|b))?"
        r"(?:\s*(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD))?",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:around|approx(?:imately)?|about|roughly|nearly|almost|at\s+least|up\s+to|"
        r"more\s+than|less\s+than|over|under|est\.?|estimate[d]?|circa)\s+"
        r"(?:(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD|\$|€)\s*)?\d[\d.,]*"
        r"(?:\s*(?:million|billion|thousand|juta|miliar|ribu|jt|rb|mn|bn|mm|k|m|b))?"
        r"(?:\s*(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD))?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD|\$|€)\s*)?\d[\d.,]*\s+or\s+"
        r"(?:(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD|\$|€)\s*)?\d[\d.,]*"
        r"(?:\s*(?:million|billion|thousand|juta|miliar|ribu|jt|rb|mn|bn|mm|k|m|b))?"
        r"(?:\s*(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD))?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:(?:IDR|Rp\.?|Rupiah|USD|EUR|SGD|\$|€)\s*)?\d+(?:[.,]\d+)?\s*"
        r"(?:million|billion|thousand|juta|miliar|ribu|jt|rb|mn|bn|mm|k|m|b)\b",
        re.IGNORECASE,
    ),
)

_CURRENCY_PREFIX_AMOUNT_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?P<sign>-|−)?"
    r"(?P<curr>US\$|S\$|A\$|HK\$|NZ\$|C\$|\$|€|£|¥|₹|"
    r"IDR|IDRR+|Rp\.{2,}|Rpp+\.?|Rp\.?|Rupiah|"
    r"USD|EUR|SGD|GBP|JPY|AUD|MYR|THB|CNY|RMB|INR|PHP|HKD|KRW|CHF|CAD|NZD)"
    r"\s*"
    r"(?P<inner_open>\()?(?P<inner_sign>-|−)?"
    r"(?P<num>\d{1,3}(?: \d{2,3})+(?:[.,]+\d+)?|\d+(?:[.,]+\d+)*)"
    r"(?P<inner_close>\))?",
    re.IGNORECASE,
)

_CURRENCY_SUFFIX_AMOUNT_RE = re.compile(
    r"(?<![A-Za-z0-9\-])"
    r"(?P<sign>-|−)?"
    r"(?P<num>\d{1,3}(?: \d{2,3})+(?:[.,]+\d+)?|\d+(?:[.,]+\d+)*)"
    r"\s+(?P<curr>IDR|Rp\.?|Rupiah|USD|EUR|SGD|GBP|JPY|AUD|MYR|THB|CNY|INR)\b",
    re.IGNORECASE,
)

_NON_AMOUNT_MASK_RE = re.compile(
    r"\b(?:INV[-/]?\d{2,4}(?:[-/]\d{1,6})?|EMP-\d{3,6}|\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)


def _overlaps(span: tuple[int, int], existing: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(start < ex_end and end > ex_start for ex_start, ex_end in existing)


def _extract_invoice_amount_candidates(text: str) -> tuple[str | None, str | None, list[str]]:
    """Extract raw amount text, explicit currency code, and all plausible candidates.

    Never confuses invoice numbers, employee IDs, ISO dates, or quantities with
    monetary amounts. Monetary normalization is executed in ``money_parser.py``.
    """
    masked = _NON_AMOUNT_MASK_RE.sub(lambda m: "#" * len(m.group(0)), text)
    spans: list[tuple[int, int]] = []
    candidates: list[str] = []

    # 1. Explicit currency-prefixed amounts (supports Indonesian, US, spaces, negatives, malformed).
    for match in _CURRENCY_PREFIX_AMOUNT_RE.finditer(masked):
        start, end = match.span()
        # Only retain closing parenthesis when an opening parenthesis was matched.
        if match.group("inner_close") and not match.group("inner_open"):
            end -= 1
        raw_text = text[start:end].strip().rstrip(".,;")
        spans.append((start, end))
        candidates.append(raw_text)

    # 2. Trailing currency amounts (e.g., "12.500.000 IDR").
    for match in _CURRENCY_SUFFIX_AMOUNT_RE.finditer(masked):
        span = match.span()
        if _overlaps(span, spans):
            continue
        raw_text = text[span[0] : span[1]].strip().rstrip(".,;")
        spans.append(span)
        candidates.append(raw_text)

    # 3. Ambiguous phrases (ranges, approximations, scale suffixes like "1.2m").
    ambiguous_hits: list[str] = []
    for pattern in _AMBIGUOUS_AMOUNT_PATTERNS:
        for match in pattern.finditer(masked):
            span = match.span()
            raw_phrase = text[span[0] : span[1]].strip().rstrip(".,;")
            if _overlaps(span, spans):
                # Prefer the wider ambiguous phrase over an inner currency-only token.
                overlapped_indices = [
                    idx for idx, ex in enumerate(spans) if span[0] <= ex[0] and span[1] >= ex[1]
                ]
                if overlapped_indices:
                    for idx in sorted(overlapped_indices, reverse=True):
                        spans.pop(idx)
                        candidates.pop(idx)
                    spans.append(span)
                    candidates.append(raw_phrase)
                    ambiguous_hits.append(raw_phrase)
                continue
            spans.append(span)
            candidates.append(raw_phrase)
            ambiguous_hits.append(raw_phrase)

    # 4. If nothing matched yet, look for a bare numeric amount after explicit payment words.
    if not candidates:
        bare_match = re.search(
            r"\b(?:pay|amount|total|of)\s+(?P<num>(?:-|−)?\d+(?:[.,]+\d+)*)\b",
            masked,
            flags=re.IGNORECASE,
        )
        if bare_match:
            candidate_num = bare_match.group("num").strip().rstrip(".,;")
            if "#" not in candidate_num:
                candidates.append(candidate_num)

    # Deduplicate while preserving original order (case/whitespace insensitive).
    unique_candidates: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        key = re.sub(r"\s+", " ", item.strip().lower())
        if key not in seen:
            seen.add(key)
            unique_candidates.append(item)

    if not unique_candidates:
        return None, None, []

    primary_amount_text = unique_candidates[0]
    currency: str | None = None
    upper_primary = primary_amount_text.upper()
    if re.search(r"\b(?:IDR|RUPIAH)\b|\bRP\.?", upper_primary):
        currency = "IDR"
    elif re.search(r"\bUSD\b|\$", upper_primary):
        currency = "USD"
    elif re.search(r"\bEUR\b|€", upper_primary):
        currency = "EUR"
    elif re.search(r"\bSGD\b|S\$", upper_primary):
        currency = "SGD"
    elif re.search(r"\b(?:GBP|JPY|AUD|MYR|THB|CNY|RMB|INR|PHP|HKD|KRW)\b|£|¥|₹", upper_primary):
        curr_tok = re.search(
            r"\b(GBP|JPY|AUD|MYR|THB|CNY|RMB|INR|PHP|HKD|KRW)\b", upper_primary
        )
        currency = curr_tok.group(1) if curr_tok else None

    return primary_amount_text, currency, unique_candidates


def _extract_invoice(
    text: str,
    classification: ClassificationResult,
) -> ExtractionResult:
    missing_fields: list[str] = []
    warnings: list[str] = []

    amount_text, currency, candidate_amounts = _extract_invoice_amount_candidates(text)

    if amount_text is not None and currency is None:
        warnings.append(
            "Amount found without an explicit supported currency code; currency was not guessed."
        )

    if len(candidate_amounts) > 1:
        warnings.append(
            f"Multiple plausible payment amounts detected: {', '.join(candidate_amounts)}."
        )

    if amount_text is None:
        missing_fields.append("amount_text")
    elif currency is None:
        missing_fields.append("currency")

    invoice_number: str | None = None
    inv_code_match = re.search(r"\b(INV[-/]?\d{2,4}(?:[-/]\d{1,6})?)\b", text, re.IGNORECASE)
    if inv_code_match:
        invoice_number = inv_code_match.group(1).upper().rstrip(".,")
    else:
        labeled_inv = re.search(
            r"\binvoice\s*(?:number|no\.?|#|id)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/]{2,30})\b",
            text,
            flags=re.IGNORECASE,
        )
        if labeled_inv and re.search(r"\d", labeled_inv.group(1)):
            invoice_number = labeled_inv.group(1).upper().rstrip(".,")

    if invoice_number is None:
        missing_fields.append("invoice_number")

    supplier_name: str | None = None
    supplier_match = re.search(
        r"\b(?:supplier|vendor)\s+([A-Z][A-Za-z0-9&.\- ]{1,60}?)"
        r"(?=\s+(?:invoice|for|of|amount|IDR|Rp\.?|USD|EUR|SGD|INV|\d)|\s*[,.]|$)",
        text,
    )
    if supplier_match:
        candidate = supplier_match.group(1).strip(" .,-")
        if candidate and candidate.lower() not in {"payment", "invoice", "bill"}:
            supplier_name = candidate

    if not re.search(r"\binvoice\b", text, re.IGNORECASE) and supplier_name is None:
        warnings.append("Invoice details appear indirect; please verify against source document.")

    requires_review = bool(classification.requires_review or missing_fields or len(candidate_amounts) > 1)
    if classification.ambiguity_reason:
        warnings.append(classification.ambiguity_reason)

    payload = InvoiceExtractionData(
        amount_text=amount_text,
        currency=currency,
        invoice_number=invoice_number,
        supplier_name=supplier_name,
        confidence=classification.confidence,
        requires_review=requires_review,
        missing_fields=missing_fields,
        warnings=warnings,
    )
    extracted_dict = payload.model_dump(mode="json")
    extracted_dict["candidate_amounts"] = candidate_amounts
    extracted_dict["classification_indicators"] = classification.matched_indicators
    extracted_dict["category_scores"] = classification.category_scores

    return ExtractionResult(
        category=RequestCategory.INVOICE,
        currency=currency,
        invoice_number=invoice_number,
        confidence=classification.confidence,
        requires_review=requires_review,
        missing_fields=missing_fields,
        warnings=warnings,
        extracted_data=extracted_dict,
    )


def _extract_system_access(
    text: str,
    classification: ClassificationResult,
    requester_employee_id: str | None,
) -> ExtractionResult:
    missing_fields: list[str] = []
    warnings: list[str] = []

    lowered = text.lower()
    system_name: str | None = None
    for needle, canonical in _KNOWN_SYSTEMS:
        if re.search(rf"\b{re.escape(needle)}\b", lowered):
            system_name = canonical
            break

    if system_name is None:
        contextual_patterns = (
            r"\baccess\s+(?:to|for|on)\s+(?:the\s+)?([A-Za-z][A-Za-z0-9 _\-]{1,40})",
            r"\b(?:enable|activate|unlock|provision)\s+(?:my\s+|the\s+|an?\s+)?([A-Za-z][A-Za-z0-9 _\-]{1,30})\s+account\b",
            r"\bpermissions?\s+(?:to|for|on)\s+(?:the\s+)?([A-Za-z][A-Za-z0-9 _\-]{1,40})",
        )
        for pattern in contextual_patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                raw_target = re.split(
                    r"\b(?:immediately|asap|please|urgently|today|tomorrow|now|because|for|so|with)\b|[.,;!]",
                    match.group(1),
                    maxsplit=1,
                    flags=re.IGNORECASE,
                )[0].strip()
                tokens = [tok for tok in raw_target.split() if tok.lower() not in _ACCESS_STOP_WORDS]
                if tokens:
                    system_name = " ".join(tokens[:4])
                    break

    if system_name is None:
        missing_fields.append("system_name")

    requested_access_level: str | None = None
    if re.search(r"\b(?:read[- ]?only|viewer|view[- ]?only)\b", lowered):
        requested_access_level = "read_only"
    elif re.search(r"\b(?:read[- ]?write|editor|write\s+access|edit\s+access)\b", lowered):
        requested_access_level = "read_write"
    elif re.search(r"\b(?:administrator|admin|root|superuser|super\s+user|owner|full\s+control|privileged)\b", lowered):
        requested_access_level = "administrator"
    elif re.search(r"\b(?:standard|basic|member|user)\s+(?:access|role|permissions?)\b", lowered):
        requested_access_level = "standard"

    if requested_access_level is None:
        warnings.append("Access level was not explicitly specified in the request text.")

    emp_match = re.search(r"\b(EMP-\d{3,6})\b", text, flags=re.IGNORECASE)
    employee_id_source = "request_text" if emp_match else ("requester_profile" if requester_employee_id else "unspecified")
    extracted_employee_id = emp_match.group(1).upper() if emp_match else requester_employee_id

    requires_review = bool(classification.requires_review or missing_fields)
    if classification.ambiguity_reason:
        warnings.append(classification.ambiguity_reason)

    payload = SystemAccessExtractionData(
        system_name=system_name,
        requested_access_level=requested_access_level,
        employee_id=extracted_employee_id,
        confidence=classification.confidence,
        requires_review=requires_review,
        missing_fields=missing_fields,
        warnings=warnings,
    )
    extracted_dict = payload.model_dump(mode="json")
    extracted_dict["employee_id_source"] = employee_id_source
    extracted_dict["classification_indicators"] = classification.matched_indicators
    extracted_dict["category_scores"] = classification.category_scores

    return ExtractionResult(
        category=RequestCategory.SYSTEM_ACCESS,
        system_name=system_name,
        confidence=classification.confidence,
        requires_review=requires_review,
        missing_fields=missing_fields,
        warnings=warnings,
        extracted_data=extracted_dict,
    )


def _safe_date(year: int, month: int, day: int, raw: str, warnings: list[str]) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        warnings.append(f"Invalid calendar date encountered: '{raw}'.")
        return None


def _parse_month_day(
    month_str: str,
    day_str: str,
    year_str: str | None,
    ref_date: date,
    raw: str,
    warnings: list[str],
    *,
    default_year: int | None = None,
) -> tuple[date | None, bool]:
    month = _MONTH_MAP[month_str.lower()]
    day = int(day_str)
    if year_str is not None:
        return _safe_date(int(year_str), month, day, raw, warnings), False

    if default_year is not None:
        parsed = _safe_date(default_year, month, day, raw, warnings)
        return parsed, True

    candidate = _safe_date(ref_date.year, month, day, raw, warnings)
    if candidate is None:
        return None, False
    # When year is omitted, choose the reference year (or next year if already passed).
    if candidate < ref_date:
        next_candidate = _safe_date(ref_date.year + 1, month, day, raw, warnings)
        return next_candidate, True
    return candidate, True


def _next_weekday(ref_date: date, target_weekday: int, *, force_next_week: bool) -> date:
    days_ahead = (target_weekday - ref_date.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    elif force_next_week and days_ahead < 7:
        days_ahead += 7
    return ref_date + timedelta(days=days_ahead)


def _extract_leave(
    text: str,
    classification: ClassificationResult,
    reference_date: date | None,
    reference_tz: str,
) -> ExtractionResult:
    ref_date, ref_tz = _resolve_reference_date(reference_date, reference_tz)
    missing_fields: list[str] = []
    warnings: list[str] = []
    used_reference_date = False
    year_inferred = False
    invalid_date_found = False

    start_date: date | None = None
    end_date: date | None = None
    raw_start_text: str | None = None
    raw_end_text: str | None = None

    # 1. ISO date range or single ISO dates.
    iso_matches = list(re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", text))
    if iso_matches:
        raw_start_text = iso_matches[0].group(0)
        start_date = _safe_date(
            int(iso_matches[0].group(1)),
            int(iso_matches[0].group(2)),
            int(iso_matches[0].group(3)),
            raw_start_text,
            warnings,
        )
        if start_date is None:
            invalid_date_found = True
        if len(iso_matches) >= 2:
            raw_end_text = iso_matches[1].group(0)
            end_date = _safe_date(
                int(iso_matches[1].group(1)),
                int(iso_matches[1].group(2)),
                int(iso_matches[1].group(3)),
                raw_end_text,
                warnings,
            )
            if end_date is None:
                invalid_date_found = True

    # 2. Natural-language month/day range: "January 5 to January 7[, 2027]"
    if not iso_matches:
        md_range = re.search(
            rf"\b(?P<m1>{_MONTH_NAMES_PATTERN})\s+(?P<d1>\d{{1,2}})(?:,?\s+(?P<y1>\d{{4}}))?\s*"
            rf"(?:to|through|until|-|–)\s*"
            rf"(?P<m2>{_MONTH_NAMES_PATTERN})\s+(?P<d2>\d{{1,2}})(?:,?\s+(?P<y2>\d{{4}}))?\b",
            text,
            flags=re.IGNORECASE,
        )
        if md_range:
            raw_start_text = f"{md_range.group('m1')} {md_range.group('d1')}" + (
                f", {md_range.group('y1')}" if md_range.group("y1") else ""
            )
            raw_end_text = f"{md_range.group('m2')} {md_range.group('d2')}" + (
                f", {md_range.group('y2')}" if md_range.group("y2") else ""
            )
            shared_year = int(md_range.group("y2")) if md_range.group("y2") and not md_range.group("y1") else None
            start_date, inferred_1 = _parse_month_day(
                md_range.group("m1"),
                md_range.group("d1"),
                md_range.group("y1"),
                ref_date,
                raw_start_text,
                warnings,
                default_year=shared_year,
            )
            end_date, inferred_2 = _parse_month_day(
                md_range.group("m2"),
                md_range.group("d2"),
                md_range.group("y2"),
                ref_date,
                raw_end_text,
                warnings,
                default_year=start_date.year if start_date and not md_range.group("y2") else None,
            )
            if start_date is None or end_date is None:
                invalid_date_found = True
            year_inferred = inferred_1 or inferred_2
            if year_inferred:
                used_reference_date = True
        else:
            # 3. Same-month range: "January 5 to 7, 2027"
            same_month = re.search(
                rf"\b(?P<m>{_MONTH_NAMES_PATTERN})\s+(?P<d1>\d{{1,2}})\s*(?:to|through|until|-|–)\s*(?P<d2>\d{{1,2}})(?:,?\s+(?P<y>\d{{4}}))?\b",
                text,
                flags=re.IGNORECASE,
            )
            if same_month:
                raw_start_text = f"{same_month.group('m')} {same_month.group('d1')}"
                raw_end_text = f"{same_month.group('m')} {same_month.group('d2')}"
                start_date, inf1 = _parse_month_day(
                    same_month.group("m"),
                    same_month.group("d1"),
                    same_month.group("y"),
                    ref_date,
                    raw_start_text,
                    warnings,
                )
                end_date, inf2 = _parse_month_day(
                    same_month.group("m"),
                    same_month.group("d2"),
                    same_month.group("y"),
                    ref_date,
                    raw_end_text,
                    warnings,
                    default_year=start_date.year if start_date and not same_month.group("y") else None,
                )
                if start_date is None or end_date is None:
                    invalid_date_found = True
                year_inferred = inf1 or inf2
                if year_inferred:
                    used_reference_date = True
            else:
                # 4. Single natural-language date: "January 5[, 2027]" or "5 January 2027"
                single_md = re.search(
                    rf"\b(?P<m>{_MONTH_NAMES_PATTERN})\s+(?P<d>\d{{1,2}})(?:,?\s+(?P<y>\d{{4}}))?\b",
                    text,
                    flags=re.IGNORECASE,
                )
                single_dm = re.search(
                    rf"\b(?P<d>\d{{1,2}})\s+(?P<m>{_MONTH_NAMES_PATTERN})(?:,?\s+(?P<y>\d{{4}}))?\b",
                    text,
                    flags=re.IGNORECASE,
                )
                chosen = single_md or single_dm
                if chosen:
                    raw_start_text = chosen.group(0)
                    start_date, inferred = _parse_month_day(
                        chosen.group("m"),
                        chosen.group("d"),
                        chosen.group("y"),
                        ref_date,
                        raw_start_text,
                        warnings,
                    )
                    if start_date is None:
                        invalid_date_found = True
                    year_inferred = inferred
                    if year_inferred:
                        used_reference_date = True

    # 5. Controlled relative dates ("next Monday", "starting Monday", "tomorrow").
    if start_date is None and not invalid_date_found:
        weekday_match = re.search(
            r"\b(?:(?P<qual>next|this|starting|from|on)\s+)?(?P<wd>monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
            text,
            flags=re.IGNORECASE,
        )
        if weekday_match:
            qual = (weekday_match.group("qual") or "").lower()
            wd_name = weekday_match.group("wd").lower()
            target_wd = _WEEKDAY_MAP[wd_name]
            force_next = qual == "next"
            start_date = _next_weekday(ref_date, target_wd, force_next_week=force_next)
            raw_start_text = weekday_match.group(0)
            used_reference_date = True
            warnings.append(
                f"Relative date '{raw_start_text}' was resolved using reference_date "
                f"{ref_date.isoformat()} ({ref_tz})."
            )
        elif re.search(r"\btomorrow\b", text, flags=re.IGNORECASE):
            start_date = ref_date + timedelta(days=1)
            raw_start_text = "tomorrow"
            used_reference_date = True
            warnings.append(
                f"Relative date 'tomorrow' was resolved using reference_date "
                f"{ref_date.isoformat()} ({ref_tz})."
            )

    if year_inferred:
        warnings.append(
            f"Year was omitted and inferred relative to reference_date "
            f"{ref_date.isoformat()} ({ref_tz})."
        )

    # Validate chronological order before assigning DB columns.
    invalid_date_range = False
    if start_date is not None and end_date is not None and end_date < start_date:
        invalid_date_range = True
        warnings.append(
            f"Invalid leave date range: end date ({end_date.isoformat()}) "
            f"is before start date ({start_date.isoformat()})."
        )
        missing_fields.append("valid_leave_date_range")
        start_date = None
        end_date = None

    # Duration extraction (explicit numeric or word number).
    leave_duration: int | None = None
    dur_num = re.search(r"\b(\d{1,3})\s*(?:business\s+|working\s+|calendar\s+)?days?\b", text, re.IGNORECASE)
    if dur_num:
        parsed_days = int(dur_num.group(1))
        if parsed_days > 0:
            leave_duration = parsed_days
        else:
            warnings.append("Leave duration must be greater than zero.")
            missing_fields.append("valid_leave_duration")
    else:
        word_pattern = "|".join(_NUMBER_WORDS.keys())
        dur_word = re.search(
            rf"\b({word_pattern})\s*(?:business\s+|working\s+|calendar\s+)?days?\b",
            text,
            flags=re.IGNORECASE,
        )
        if dur_word:
            leave_duration = _NUMBER_WORDS[dur_word.group(1).lower()]
        elif re.search(r"\b(\d+|one|a)\s+weeks?\b", text, flags=re.IGNORECASE):
            warnings.append(
                "Duration was expressed in weeks; please specify exact dates or number of leave days."
            )

    if leave_duration is None and start_date is not None and end_date is not None:
        leave_duration = (end_date - start_date).days + 1
    elif start_date is not None and end_date is None and leave_duration is not None:
        warnings.append(
            "End date was not explicitly provided; end date was not guessed from duration."
        )

    # Leave type classification.
    leave_type: str | None = None
    lowered = text.lower()
    for token in (
        "annual",
        "sick",
        "medical",
        "emergency",
        "personal",
        "vacation",
        "unpaid",
        "parental",
        "maternity",
        "paternity",
    ):
        if re.search(rf"\b{token}\b", lowered):
            leave_type = token
            break

    if invalid_date_found and "valid_leave_date" not in missing_fields:
        missing_fields.append("valid_leave_date")
    if start_date is None and not invalid_date_range and not invalid_date_found:
        missing_fields.append("leave_start_date")
    if leave_duration is None and not invalid_date_range and not invalid_date_found:
        missing_fields.append("leave_duration")

    requires_review = bool(classification.requires_review or missing_fields or invalid_date_range or invalid_date_found)
    if classification.ambiguity_reason:
        warnings.append(classification.ambiguity_reason)

    payload = LeaveExtractionData(
        leave_start_date=start_date,
        leave_end_date=end_date,
        leave_duration=leave_duration,
        leave_type=leave_type,
        confidence=classification.confidence,
        requires_review=requires_review,
        missing_fields=missing_fields,
        warnings=warnings,
    )
    extracted_dict = payload.model_dump(mode="json")
    if raw_start_text:
        extracted_dict["raw_leave_start_date"] = raw_start_text
    if raw_end_text:
        extracted_dict["raw_leave_end_date"] = raw_end_text
    if used_reference_date:
        extracted_dict["reference_date"] = ref_date.isoformat()
        extracted_dict["reference_timezone"] = ref_tz
    extracted_dict["classification_indicators"] = classification.matched_indicators
    extracted_dict["category_scores"] = classification.category_scores

    return ExtractionResult(
        category=RequestCategory.LEAVE,
        leave_start_date=start_date,
        leave_end_date=end_date,
        leave_duration=leave_duration,
        confidence=classification.confidence,
        requires_review=requires_review,
        missing_fields=missing_fields,
        warnings=warnings,
        extracted_data=extracted_dict,
    )


def _extract_equipment(
    text: str,
    classification: ClassificationResult,
) -> ExtractionResult:
    missing_fields: list[str] = []
    warnings: list[str] = []
    lowered = text.lower()

    equipment_type: str | None = None
    for needle, canonical in _EQUIPMENT_TYPES:
        pattern = r"\b(?:mouse|mice)\b" if needle == "mouse" else rf"\b{re.escape(needle)}s?\b"
        if re.search(pattern, lowered):
            equipment_type = canonical
            break

    if equipment_type is None:
        missing_fields.append("equipment_type")

    quantity: int | None = None
    if equipment_type is not None:
        qty_explicit = re.search(r"\b(?:qty|quantity)\s*[:=]?\s*(\d{1,3})\b", text, re.IGNORECASE)
        if qty_explicit:
            val = int(qty_explicit.group(1))
            quantity = val if val > 0 else None
        else:
            item_noun = re.escape(equipment_type.split()[-1])
            qty_before = re.search(rf"\b(\d{{1,3}})\s+(?:[a-z]+\s+)?{item_noun}s?\b", lowered)
            if qty_before:
                val = int(qty_before.group(1))
                quantity = val if val > 0 else None
            else:
                words_pat = "|".join(_NUMBER_WORDS.keys())
                qty_word = re.search(rf"\b({words_pat})\s+(?:[a-z]+\s+)?{item_noun}s?\b", lowered)
                if qty_word:
                    quantity = _NUMBER_WORDS[qty_word.group(1)]
                elif re.search(rf"\b(?:a|an|one|second|replacement|new)\s+(?:[a-z]+\s+)?{item_noun}\b", lowered):
                    quantity = 1

    spec_patterns = (
        r"\b\d+\s*GB\s*RAM\b",
        r"\b\d+\s*(?:GB|TB)\s*SSD\b",
        r"\b\d{2}[- ]?inch\b",
        r'\b\d{2}"',
        r"\b4K\b",
        r"\bUSB[- ]?C\b",
        r"\bwireless\b",
        r"\bergonomic\b",
        r"\bmechanical\b",
        r"\b(?:Apple\s+)?M[1-4](?:\s+(?:Pro|Max))?\b",
        r"\b(?:Core\s+)?i[579]\b",
    )
    specifications: list[str] = []
    seen_specs: set[str] = set()
    for pat in spec_patterns:
        for match in re.finditer(pat, text, flags=re.IGNORECASE):
            val = match.group(0).strip()
            key = val.lower()
            if key not in seen_specs:
                seen_specs.add(key)
                specifications.append(val)

    if equipment_type is not None and not specifications:
        warnings.append(
            "No hardware specifications were provided; specifications were not invented."
        )

    business_justification: str | None = None
    just_match = re.search(
        r"\b(?:because|due to|to support|needed for|for my|in order to)\s+([^.\n]{4,140})",
        text,
        flags=re.IGNORECASE,
    )
    if just_match:
        business_justification = just_match.group(0).strip().rstrip(".,;")

    requires_review = bool(classification.requires_review or missing_fields)
    if classification.ambiguity_reason:
        warnings.append(classification.ambiguity_reason)

    payload = EquipmentExtractionData(
        equipment_type=equipment_type,
        quantity=quantity,
        specifications=specifications,
        business_justification=business_justification,
        confidence=classification.confidence,
        requires_review=requires_review,
        missing_fields=missing_fields,
        warnings=warnings,
    )
    extracted_dict = payload.model_dump(mode="json")
    extracted_dict["classification_indicators"] = classification.matched_indicators
    extracted_dict["category_scores"] = classification.category_scores

    return ExtractionResult(
        category=RequestCategory.EQUIPMENT,
        equipment_type=equipment_type,
        confidence=classification.confidence,
        requires_review=requires_review,
        missing_fields=missing_fields,
        warnings=warnings,
        extracted_data=extracted_dict,
    )


def _extract_unknown(classification: ClassificationResult) -> ExtractionResult:
    warnings: list[str] = []
    if classification.ambiguity_reason:
        warnings.append(classification.ambiguity_reason)
    else:
        warnings.append("Unable to determine request category from the supplied text.")

    missing_fields = ["category"]
    payload = UnknownExtractionData(
        confidence=classification.confidence,
        requires_review=True,
        missing_fields=missing_fields,
        warnings=warnings,
    )
    extracted_dict = payload.model_dump(mode="json")
    extracted_dict["classification_indicators"] = classification.matched_indicators
    extracted_dict["category_scores"] = classification.category_scores

    return ExtractionResult(
        category=RequestCategory.UNKNOWN,
        confidence=classification.confidence,
        requires_review=True,
        missing_fields=missing_fields,
        warnings=warnings,
        extracted_data=extracted_dict,
    )


def extract_request_data(
    text: str,
    classification: ClassificationResult,
    *,
    requester_employee_id: str | None = None,
    reference_date: date | None = None,
    reference_tz: str = DEFAULT_REFERENCE_TIMEZONE,
) -> ExtractionResult:
    """Extract structured category-specific fields from original request text."""
    category = classification.category
    if category == RequestCategory.INVOICE:
        return _extract_invoice(text, classification)
    if category == RequestCategory.SYSTEM_ACCESS:
        return _extract_system_access(text, classification, requester_employee_id)
    if category == RequestCategory.LEAVE:
        return _extract_leave(text, classification, reference_date, reference_tz)
    if category == RequestCategory.EQUIPMENT:
        return _extract_equipment(text, classification)
    return _extract_unknown(classification)
