"""Deterministic rule-based request classifier for WorkFlowGuard.

NOTE: Confidence values returned by this module are deterministic heuristic
scores reflecting matched rule weights, NOT statistically calibrated AI/ML
model accuracy metrics. Ambiguous or unmatched requests are explicitly flagged
with ``requires_review=True`` rather than forced into an arbitrary category.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.states import RequestCategory
from app.schemas.request import ClassificationResult


@dataclass(frozen=True)
class _Rule:
    label: str
    pattern: re.Pattern[str]
    weight: float


def _phrase(label: str, expr: str, weight: float) -> _Rule:
    return _Rule(label=label, pattern=re.compile(expr, re.IGNORECASE), weight=weight)


_CATEGORY_RULES: dict[RequestCategory, tuple[_Rule, ...]] = {
    RequestCategory.INVOICE: (
        _phrase("invoice_keyword", r"\binvoices?\b", 3.0),
        _phrase("invoice_number_pattern", r"\bINV[-/]?\d{2,4}(?:[-/]\d{1,6})?\b", 3.5),
        _phrase("supplier_payment", r"\b(?:supplier|vendor)\s+payment\b", 3.5),
        _phrase("pay_supplier_vendor", r"\bpay\s+(?:the\s+)?(?:supplier|vendor)\b", 3.0),
        _phrase("settle_invoice_or_bill", r"\b(?:settle|release|process)\s+(?:an?\s+|the\s+|outstanding\s+)?(?:supplier\s+|vendor\s+)?(?:invoice|payment|bill)\b", 3.0),
        _phrase("currency_idr", r"\b(?:IDR|Rp\.?)\s*\d[\d.,]*", 2.0),
        _phrase("currency_other", r"\b(?:USD|EUR|SGD)\s*\d[\d.,]*", 2.0),
        _phrase("payment_term", r"\b(?:payment|billing|bill|remittance|wire\s+transfer)\b", 1.5),
        _phrase("vendor_supplier", r"\b(?:supplier|vendor)\b", 1.0),
    ),
    RequestCategory.SYSTEM_ACCESS: (
        _phrase("access_request_phrase", r"\b(?:grant|give|provide|need|request|enable)\b.{0,30}\baccess\b", 3.5),
        _phrase("admin_permissions", r"\b(?:admin|administrator|root|superuser|privileged)\s+(?:access|permissions?|rights?|role)\b", 3.5),
        _phrase("enable_account", r"\b(?:enable|activate|unlock|provision|create)\s+(?:my\s+|an?\s+)?(?:\w+\s+){0,2}account\b", 3.0),
        _phrase("production_db", r"\b(?:production|prod|staging)\s+(?:database|db)\b", 3.0),
        _phrase("access_keyword", r"\b(?:access|permissions?|privileges?|login|credentials?)\b", 2.0),
        _phrase("known_enterprise_system", r"\b(?:CRM|Salesforce|ERP|SAP|Jira|Confluence|GitHub|GitLab|Slack|VPN|AWS|GCP|Azure|Okta|BigQuery|Snowflake|HRIS)\b", 2.0),
        _phrase("read_write_level", r"\b(?:read[- ]?only|read[- ]?write|viewer|editor)\b", 1.5),
    ),
    RequestCategory.LEAVE: (
        _phrase("leave_keyword", r"\b(?:annual|sick|medical|personal|emergency|unpaid|parental|maternity|paternity|paid)?\s*leave\b", 3.0),
        _phrase("days_off_phrase", r"\b(?:days?|week|weeks)\s+off\b", 3.5),
        _phrase("time_off_phrase", r"\btime\s+off\b", 3.0),
        _phrase("vacation_keyword", r"\b(?:vacation|holiday|pto|day\s+off)\b", 3.0),
        _phrase("leave_date_range", r"\b(?:leave|vacation|off)\b.{0,25}\bfrom\b.{1,30}\bto\b", 2.5),
        _phrase("sick_day", r"\b(?:out\s+sick|sick\s+day|medical\s+appointment|calling\s+in\s+sick)\b", 2.5),
        _phrase("absence_keyword", r"\b(?:absence|absent)\b", 1.5),
    ),
    RequestCategory.EQUIPMENT: (
        _phrase("equipment_keyword", r"\b(?:equipment|hardware|workplace\s+device)\b", 2.5),
        _phrase("procurement_phrase", r"\b(?:procurement|procure|order|purchase|replacement|replace)\b.{0,25}\b(?:laptops?|macbooks?|notebooks?|desktops?|workstations?|monitors?|keyboards?|mouse|mice|headsets?|webcams?|docking\s+stations?|chairs?|desks?|printers?|scanners?|tablets?|phones?)\b", 3.5),
        _phrase("hardware_item", r"\b(?:laptops?|macbooks?|notebooks?|desktops?|workstations?|monitors?|keyboards?|mouse|mice|headsets?|webcams?|docking\s+stations?|office\s+chairs?|standing\s+desks?|chairs?|desks?|printers?|scanners?|tablets?|chargers?|adapters?)\b", 3.0),
        _phrase("specs_indicator", r"\b(?:\d+\s*GB\s*RAM|\d+\s*(?:GB|TB)\s*SSD|27[- ]?inch|4K|ergonomic|mechanical)\b", 1.5),
        _phrase("procurement_keyword", r"\b(?:procurement|procure)\b", 2.0),
    ),
}

_MAX_NORMALIZING_SCORE = 6.5
_AMBIGUITY_MIN_RUNNER_UP_SCORE = 2.5
_AMBIGUITY_RATIO_THRESHOLD = 0.65


def classify_request(text: str) -> ClassificationResult:
    """Classify raw employee request text deterministically.

    Returns ``unknown`` with ``requires_review=True`` when no rules match or
    when top categories are tied. Flags ``requires_review=True`` when a second
    category also matches strongly.
    """
    cleaned = (text or "").strip()
    scores: dict[str, float] = {}
    indicators_by_cat: dict[RequestCategory, list[str]] = {}

    for category, rules in _CATEGORY_RULES.items():
        total_score = 0.0
        matched: list[str] = []
        for rule in rules:
            if rule.pattern.search(cleaned):
                total_score += rule.weight
                matched.append(f"{category.value}:{rule.label}")
        scores[category.value] = round(total_score, 2)
        indicators_by_cat[category] = matched

    ranked = sorted(
        scores.items(),
        key=lambda item: item[1],
        reverse=True,
    )
    top_cat_name, top_score = ranked[0]
    second_cat_name, second_score = ranked[1]

    if top_score == 0.0:
        return ClassificationResult(
            category=RequestCategory.UNKNOWN,
            confidence=0.0,
            matched_indicators=[],
            category_scores=scores,
            requires_review=True,
            ambiguity_reason=(
                "No deterministic category indicators matched the request text. "
                "Manual review or additional detail is required."
            ),
        )

    # Exact tie between multiple categories: never force an arbitrary choice.
    if second_score == top_score:
        tied = [name for name, value in ranked if value == top_score]
        tied_indicators: list[str] = []
        for name in tied:
            tied_indicators.extend(indicators_by_cat[RequestCategory(name)])
        return ClassificationResult(
            category=RequestCategory.UNKNOWN,
            confidence=round(min(0.45, top_score / (_MAX_NORMALIZING_SCORE * 2.0)), 2),
            matched_indicators=tied_indicators,
            category_scores=scores,
            requires_review=True,
            ambiguity_reason=(
                f"Request matches multiple categories equally ({', '.join(tied)}). "
                "Please submit separate requests or clarify the primary intent."
            ),
        )

    top_category = RequestCategory(top_cat_name)
    requires_review = False
    ambiguity_reason: str | None = None
    matched_indicators = list(indicators_by_cat[top_category])

    if (
        second_score >= _AMBIGUITY_MIN_RUNNER_UP_SCORE
        and (second_score / top_score) >= _AMBIGUITY_RATIO_THRESHOLD
    ):
        requires_review = True
        ambiguity_reason = (
            f"Multiple categories matched strongly: '{top_cat_name}' "
            f"(score={top_score}) and '{second_cat_name}' (score={second_score}). "
            "Clarification is required before routing."
        )
        matched_indicators.extend(indicators_by_cat[RequestCategory(second_cat_name)])
        margin_factor = max(0.3, (top_score - second_score) / top_score)
        confidence = round(min(0.7, max(0.35, (top_score / _MAX_NORMALIZING_SCORE) * margin_factor)), 2)
    else:
        raw_confidence = min(0.98, 0.45 + (top_score / _MAX_NORMALIZING_SCORE) * 0.50)
        if second_score > 0:
            raw_confidence -= min(0.15, (second_score / top_score) * 0.15)
        confidence = round(max(0.30, min(0.98, raw_confidence)), 2)

    return ClassificationResult(
        category=top_category,
        confidence=confidence,
        matched_indicators=matched_indicators,
        category_scores=scores,
        requires_review=requires_review,
        ambiguity_reason=ambiguity_reason,
    )
