"""Deterministic, context-aware PII detector using safe aggregate profiles only.

Never reads raw CSV files or stores sample values. Combines column naming,
logical data types, abstract format-shape ratios, and source business context.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.schemas.classification import ClassificationCategory

CONFIDENCE_DISCLAIMER = (
    "Rule-based deterministic evidence scores (0-100), not statistically "
    "calibrated probabilities or legal compliance determinations."
)

# Controlled naming signal sets (matched against normalized snake_case tokens/names).
_EMAIL_NAMES = frozenset(
    {"email", "email_address", "work_email", "contact_email", "user_email", "e_mail", "mail_address"}
)
_PHONE_NAMES = frozenset(
    {
        "phone", "phone_number", "mobile", "mobile_number", "telephone",
        "tel", "contact_number", "cell_phone", "work_phone", "home_phone",
    }
)
_PERSON_NAME_NAMES = frozenset(
    {
        "customer_name", "employee_name", "person_name", "full_name",
        "first_name", "last_name", "given_name", "surname", "contact_name",
        "applicant_name", "recipient_name", "patient_name",
    }
)
_NATIONAL_ID_NAMES = frozenset(
    {
        "national_id", "government_id", "gov_id", "identity_number",
        "citizen_id", "nik", "ssn", "passport_number", "national_identity",
        "national_id_number", "ktp_number", "tax_id",
    }
)
_TRANSACTION_ID_NAMES = frozenset(
    {
        "order_number", "order_id", "transaction_id", "invoice_number",
        "invoice_id", "receipt_number", "tracking_number", "reference_number",
        "payment_reference", "payment_ref", "customer_id", "employee_id",
        "log_id", "session_id", "request_id", "user_id", "ticket_id",
        "product_id", "sku", "tenant_id", "record_id", "event_id",
    }
)
_ADDRESS_NAMES = frozenset(
    {
        "address", "shipping_address", "billing_address", "residential_address",
        "home_address", "street_address", "mailing_address", "postal_address",
        "physical_address",
    }
)
_HIGH_SENSITIVITY_FINANCIAL_NAMES = frozenset(
    {
        "credit_card", "card_number", "bank_account", "bank_account_number",
        "iban", "account_number", "routing_number", "swift_code", "cvv",
    }
)
_PERSONAL_FINANCIAL_NAMES = frozenset(
    {"salary", "wage", "wages", "compensation", "payroll", "bonus", "annual_income", "income"}
)
_COMMERCIAL_FINANCIAL_NAMES = frozenset(
    {
        "total_amount", "amount", "price", "subtotal", "order_total",
        "unit_price", "discount_amount", "tax_amount", "fee", "revenue",
        "transaction_amount", "payment_amount",
    }
)
_BIRTH_DATE_NAMES = frozenset({"dob", "date_of_birth", "birth_date", "birthdate"})
_SEMI_STRUCTURED_TEXT_NAMES = frozenset(
    {
        "metadata", "payload", "attributes", "extras", "properties",
        "event_details", "details", "notes", "comment", "comments",
        "message", "raw_log", "log_message", "free_text", "remarks",
    }
)
_ORGANIZATIONAL_NAMES = frozenset(
    {
        "department", "employment_status", "job_title", "role", "team",
        "division", "office", "payment_status", "order_status", "status",
        "event_type", "event_name", "category", "city", "country",
        "region", "state", "province", "locale", "currency", "channel",
    }
)
_GENERIC_COLUMN_RE = re.compile(
    r"^(?:field|col|column|attr|attribute|var|val|value|data|misc|unknown|extra|temp|unnamed)[_\-]?\d*$"
)
_DATE_NAME_RE = re.compile(r"(?:^date_|_date$|^date$|_at$|_timestamp$|^timestamp$|_time$)")

_HR_CONTEXT_KEYWORDS = frozenset({"hr", "human resource", "employee", "payroll", "staff", "workforce"})
_ORDER_CONTEXT_KEYWORDS = frozenset({"order", "commerce", "e-commerce", "transaction", "billing", "fulfillment"})
_CRM_CONTEXT_KEYWORDS = frozenset({"crm", "customer", "client", "account"})


@dataclass(frozen=True)
class DetectionInput:
    """Safe metadata and aggregate profiling signals supplied to the detector."""

    source_id: str
    source_name: str
    source_description: str | None
    business_purpose: str | None
    column_name: str
    data_type: str
    inferred_data_type: str
    total_rows: int
    null_count: int
    non_null_count: int
    distinct_count: int
    duplicate_count: int
    format_categories: dict[str, int]
    length_stats: dict[str, int | None]


@dataclass(frozen=True)
class DetectionResult:
    """Explainable output produced by the deterministic PII detector."""

    detected_type: ClassificationCategory
    confidence: float
    is_uncertain: bool
    requires_review: bool
    rule_id: str
    detection_method: str
    financial_subtype: str | None = None
    is_birth_date: bool = False
    reasons: list[str] = field(default_factory=list)
    signals: dict[str, Any] = field(default_factory=dict)


def confidence_band(score: float) -> str:
    """Map a 0-100 rule-based confidence score to its qualitative label."""
    if score >= 90:
        return "VERY_STRONG"
    if score >= 75:
        return "STRONG"
    if score >= 50:
        return "MODERATE"
    return "WEAK"


def _normalize_name(name: str) -> str:
    return re.sub(r"[\s\-]+", "_", name.strip().lower())


def _source_context_text(inp: DetectionInput) -> str:
    parts = [inp.source_name, inp.source_description or "", inp.business_purpose or ""]
    return " ".join(parts).lower()


def _has_context(context_text: str, keywords: frozenset[str]) -> bool:
    return any(kw in context_text for kw in keywords)


def _ratio(count: int, denom: int) -> float:
    if denom <= 0:
        return 0.0
    return round(count / denom, 4)


def _pct_text(count: int, denom: int) -> str:
    if denom <= 0:
        return "0 of 0 non-null values"
    return f"{count} of {denom} non-null values ({round((count / denom) * 100.0, 1)}%)"


def detect_column(inp: DetectionInput) -> DetectionResult:
    """Classify one column using column name, safe profile shapes, and source context."""
    col_norm = _normalize_name(inp.column_name)
    ctx_text = _source_context_text(inp)
    cats = inp.format_categories
    non_null = inp.non_null_count

    email_count = int(cats.get("email_like_shape", 0))
    text_email_count = int(cats.get("text_with_email_shape", 0))
    phone_count = int(cats.get("phone_like_shape", 0))
    digits_16_count = int(cats.get("digits_16", 0))
    digits_only_count = int(cats.get("digits_only", 0))
    decimal_count = int(cats.get("decimal_number", 0))
    code_id_count = int(cats.get("code_or_id_shape", 0))
    alpha_count = int(cats.get("alpha_only", 0))
    alnum_count = int(cats.get("alphanumeric", 0))
    other_text_count = int(cats.get("other_text", 0))
    json_count = int(cats.get("json_object_shape", 0))
    kv_count = int(cats.get("key_value_shape", 0))
    date_count = int(cats.get("date_shape", 0)) + int(cats.get("iso_datetime_shape", 0))

    numeric_count = digits_only_count + digits_16_count + decimal_count
    text_count = alpha_count + alnum_count + other_text_count

    email_ratio = _ratio(email_count, non_null)
    phone_ratio = _ratio(phone_count, non_null)
    digits_16_ratio = _ratio(digits_16_count, non_null)
    numeric_ratio = _ratio(numeric_count, non_null)
    code_id_ratio = _ratio(code_id_count, non_null)
    alpha_ratio = _ratio(alpha_count, non_null)
    text_ratio = _ratio(text_count, non_null)
    date_ratio = _ratio(date_count, non_null)
    semi_structured_ratio = _ratio(json_count + kv_count, non_null)

    base_signals: dict[str, Any] = {
        "column_name": inp.column_name,
        "inferred_data_type": inp.inferred_data_type,
        "total_rows": inp.total_rows,
        "non_null_count": non_null,
        "null_count": inp.null_count,
        "distinct_count": inp.distinct_count,
        "duplicate_count": inp.duplicate_count,
        "format_categories": dict(cats),
    }

    # Empty column — cannot assert a sensitive classification from zero non-null values.
    if non_null == 0:
        return DetectionResult(
            detected_type=ClassificationCategory.UNKNOWN,
            confidence=20.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_EMPTY_COLUMN",
            detection_method="profile_completeness_check",
            reasons=[
                "Column contains zero non-null values, so content-based classification is not possible."
            ],
            signals={**base_signals, "column_name_signal": col_norm},
        )

    # 1. Contextual National ID (NEVER triggered by 16-digit shape alone!).
    if col_norm in _NATIONAL_ID_NAMES or (
        "national" in col_norm and ("id" in col_norm or "num" in col_norm)
    ):
        has_hr_context = _has_context(ctx_text, _HR_CONTEXT_KEYWORDS)
        digit_like_ratio = _ratio(digits_16_count + digits_only_count, non_null)
        if digits_16_ratio >= 0.80 or digit_like_ratio >= 0.80:
            score = 96.0 if has_hr_context else 92.0
            reasons = [
                f"Column name '{inp.column_name}' strongly indicates a national identifier.",
                f"Supporting shape check: {_pct_text(digits_16_count, non_null)} match the 16-digit numeric shape.",
            ]
            if has_hr_context:
                reasons.append("Source metadata reflects HR/employee context, strengthening national-ID likelihood.")
            return DetectionResult(
                detected_type=ClassificationCategory.NATIONAL_ID,
                confidence=score,
                is_uncertain=False,
                requires_review=False,
                rule_id="RULE_NATIONAL_ID_CONTEXTUAL",
                detection_method="name_shape_and_context",
                reasons=reasons,
                signals={
                    **base_signals,
                    "column_name_match": True,
                    "digits_16_ratio": digits_16_ratio,
                    "hr_context_match": has_hr_context,
                },
            )
        if digits_16_ratio >= 0.30 or digit_like_ratio >= 0.30:
            return DetectionResult(
                detected_type=ClassificationCategory.NATIONAL_ID,
                confidence=68.0,
                is_uncertain=True,
                requires_review=True,
                rule_id="RULE_NATIONAL_ID_PARTIAL",
                detection_method="name_shape_and_context",
                reasons=[
                    f"Column name '{inp.column_name}' suggests a national identifier, "
                    f"but only {_pct_text(digits_16_count + digits_only_count, non_null)} match numeric shapes.",
                    "Human review is required to confirm actual column semantics.",
                ],
                signals={
                    **base_signals,
                    "column_name_match": True,
                    "digits_16_ratio": digits_16_ratio,
                    "hr_context_match": has_hr_context,
                },
            )
        return DetectionResult(
            detected_type=ClassificationCategory.UNKNOWN,
            confidence=35.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_NATIONAL_ID_WEAK_EVIDENCE",
            detection_method="name_shape_and_context",
            reasons=[
                f"Column name '{inp.column_name}' suggests an identity number, but numeric shape prevalence is too weak to assert NATIONAL_ID.",
                "Flagged for human verification.",
            ],
            signals={**base_signals, "column_name_match": True, "digits_16_ratio": digits_16_ratio},
        )

    # 2. Internal / Transaction / Business Identifier (explicit false-positive guard vs NATIONAL_ID).
    if col_norm in _TRANSACTION_ID_NAMES or (
        col_norm.endswith(("_id", "_number", "_ref", "_reference"))
        and any(tok in col_norm for tok in ("order", "transaction", "invoice", "payment", "customer", "employee", "log", "receipt", "tracking"))
    ):
        has_order_context = _has_context(ctx_text, _ORDER_CONTEXT_KEYWORDS)
        has_structured_id = digits_16_ratio >= 0.70 or code_id_ratio >= 0.70 or numeric_ratio >= 0.70
        if "payment" in col_norm and "reference" in col_norm:
            score = 86.0
            reasons = [
                f"Column name '{inp.column_name}' indicates a business-generated payment reference rather than a bank account or government identifier.",
                f"Format distribution shows {_pct_text(code_id_count, non_null)} matching structured reference-code shapes.",
            ]
            rule_id = "RULE_PAYMENT_REFERENCE_INTERNAL"
        elif digits_16_ratio >= 0.70 and any(tok in col_norm for tok in ("order", "transaction", "invoice")):
            score = 94.0 if has_order_context else 88.0
            reasons = [
                f"Column name '{inp.column_name}' strongly indicates a transaction/order identifier, not a national ID.",
                f"False-positive guard applied: {_pct_text(digits_16_count, non_null)} share a 16-digit shape, "
                "but numeric length alone is insufficient for NATIONAL_ID without identity context.",
            ]
            if has_order_context:
                reasons.append("Source metadata confirms e-commerce/order context.")
            rule_id = "RULE_INTERNAL_TRANSACTION_ID_FP_GUARD"
        elif has_structured_id:
            score = 90.0
            reasons = [
                f"Column name '{inp.column_name}' indicates an internal system or business identifier.",
                f"Format distribution supports structured identifier shapes ({_pct_text(code_id_count + numeric_count, non_null)}).",
            ]
            rule_id = "RULE_INTERNAL_IDENTIFIER"
        else:
            score = 72.0
            reasons = [
                f"Column name '{inp.column_name}' suggests an internal identifier, though value shapes are heterogeneous.",
            ]
            rule_id = "RULE_INTERNAL_IDENTIFIER_NAME_ONLY"

        requires_review = score < 75.0
        return DetectionResult(
            detected_type=ClassificationCategory.INTERNAL_IDENTIFIER,
            confidence=score,
            is_uncertain=requires_review,
            requires_review=requires_review,
            rule_id=rule_id,
            detection_method="name_shape_and_context",
            reasons=reasons,
            signals={
                **base_signals,
                "column_name_match": True,
                "digits_16_ratio": digits_16_ratio,
                "code_id_ratio": code_id_ratio,
                "false_positive_guard_applied": digits_16_ratio >= 0.70,
                "order_context_match": has_order_context,
            },
        )

    # 3. Email detection.
    if col_norm in _EMAIL_NAMES or "email" in col_norm:
        if email_ratio >= 0.80:
            return DetectionResult(
                detected_type=ClassificationCategory.EMAIL,
                confidence=97.0,
                is_uncertain=False,
                requires_review=False,
                rule_id="RULE_EMAIL_NAME_AND_SHAPE",
                detection_method="name_and_shape",
                reasons=[
                    f"Column name '{inp.column_name}' strongly indicates an email field.",
                    f"{_pct_text(email_count, non_null)} match the email format shape.",
                ],
                signals={**base_signals, "column_name_match": True, "email_ratio": email_ratio},
            )
        if email_ratio >= 0.30:
            return DetectionResult(
                detected_type=ClassificationCategory.EMAIL,
                confidence=70.0,
                is_uncertain=True,
                requires_review=True,
                rule_id="RULE_EMAIL_PARTIAL_SHAPE",
                detection_method="name_and_shape",
                reasons=[
                    f"Column name '{inp.column_name}' indicates email, but only {_pct_text(email_count, non_null)} match the email shape.",
                    "Human review requested to check formatting consistency.",
                ],
                signals={**base_signals, "column_name_match": True, "email_ratio": email_ratio},
            )
        if text_email_count > 0:
            return DetectionResult(
                detected_type=ClassificationCategory.FREE_TEXT_PII,
                confidence=60.0,
                is_uncertain=True,
                requires_review=True,
                rule_id="RULE_EMAIL_IN_FREE_TEXT",
                detection_method="shape_and_context",
                reasons=[
                    f"Column contains email-like patterns embedded inside free text ({_pct_text(text_email_count, non_null)}) rather than standalone email values.",
                ],
                signals={**base_signals, "text_email_ratio": _ratio(text_email_count, non_null)},
            )
        return DetectionResult(
            detected_type=ClassificationCategory.UNKNOWN,
            confidence=35.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_EMAIL_WEAK_EVIDENCE",
            detection_method="name_and_shape",
            reasons=[
                f"Column name '{inp.column_name}' suggests email, but no email-like shapes were observed.",
            ],
            signals={**base_signals, "column_name_match": True, "email_ratio": email_ratio},
        )

    # 4. Phone detection.
    if col_norm in _PHONE_NAMES or "phone" in col_norm or "mobile" in col_norm:
        if phone_ratio >= 0.80:
            return DetectionResult(
                detected_type=ClassificationCategory.PHONE,
                confidence=94.0,
                is_uncertain=False,
                requires_review=False,
                rule_id="RULE_PHONE_NAME_AND_SHAPE",
                detection_method="name_and_shape",
                reasons=[
                    f"Column name '{inp.column_name}' strongly indicates a telephone number.",
                    f"{_pct_text(phone_count, non_null)} match the phone-number shape.",
                ],
                signals={**base_signals, "column_name_match": True, "phone_ratio": phone_ratio},
            )
        if phone_ratio >= 0.30:
            return DetectionResult(
                detected_type=ClassificationCategory.PHONE,
                confidence=68.0,
                is_uncertain=True,
                requires_review=True,
                rule_id="RULE_PHONE_PARTIAL_SHAPE",
                detection_method="name_and_shape",
                reasons=[
                    f"Column name '{inp.column_name}' suggests phone data, but only {_pct_text(phone_count, non_null)} match the expected phone shape.",
                    "Human review requested.",
                ],
                signals={**base_signals, "column_name_match": True, "phone_ratio": phone_ratio},
            )
        return DetectionResult(
            detected_type=ClassificationCategory.UNKNOWN,
            confidence=35.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_PHONE_WEAK_EVIDENCE",
            detection_method="name_and_shape",
            reasons=[
                f"Column name '{inp.column_name}' suggests phone data, but observed formats do not support classification.",
            ],
            signals={**base_signals, "column_name_match": True, "phone_ratio": phone_ratio},
        )

    # 5. Person name (explicit person-name context; never labels department/city/event_type).
    if col_norm in _PERSON_NAME_NAMES:
        has_people_ctx = _has_context(ctx_text, _CRM_CONTEXT_KEYWORDS) or _has_context(
            ctx_text, _HR_CONTEXT_KEYWORDS
        )
        if alpha_ratio >= 0.80:
            score = 92.0 if has_people_ctx else 88.0
            reasons = [
                f"Column name '{inp.column_name}' explicitly indicates a personal name field.",
                f"{_pct_text(alpha_count, non_null)} match alphabetic text shapes consistent with names.",
            ]
            if has_people_ctx:
                reasons.append("Source context reflects customer/employee records.")
            return DetectionResult(
                detected_type=ClassificationCategory.PERSON_NAME,
                confidence=score,
                is_uncertain=False,
                requires_review=False,
                rule_id="RULE_PERSON_NAME_CONTEXTUAL",
                detection_method="name_shape_and_context",
                reasons=reasons,
                signals={
                    **base_signals,
                    "column_name_match": True,
                    "alpha_ratio": alpha_ratio,
                    "people_context_match": has_people_ctx,
                },
            )
        if alpha_ratio >= 0.40:
            return DetectionResult(
                detected_type=ClassificationCategory.PERSON_NAME,
                confidence=66.0,
                is_uncertain=True,
                requires_review=True,
                rule_id="RULE_PERSON_NAME_PARTIAL",
                detection_method="name_shape_and_context",
                reasons=[
                    f"Column name '{inp.column_name}' indicates a personal name, but only {_pct_text(alpha_count, non_null)} match pure alphabetic shapes.",
                ],
                signals={**base_signals, "column_name_match": True, "alpha_ratio": alpha_ratio},
            )
        return DetectionResult(
            detected_type=ClassificationCategory.UNKNOWN,
            confidence=38.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_PERSON_NAME_WEAK_EVIDENCE",
            detection_method="name_shape_and_context",
            reasons=[
                f"Column name '{inp.column_name}' suggests a name, but value shapes do not corroborate PERSON_NAME.",
            ],
            signals={**base_signals, "column_name_match": True, "alpha_ratio": alpha_ratio},
        )

    # 6. Physical / shipping address.
    if col_norm in _ADDRESS_NAMES or ("address" in col_norm and "email" not in col_norm):
        if text_ratio >= 0.70:
            return DetectionResult(
                detected_type=ClassificationCategory.ADDRESS,
                confidence=91.0,
                is_uncertain=False,
                requires_review=False,
                rule_id="RULE_ADDRESS_NAME_AND_TEXT",
                detection_method="name_and_shape",
                reasons=[
                    f"Column name '{inp.column_name}' strongly indicates a physical or shipping address.",
                    f"{_pct_text(text_count, non_null)} match structured multi-token text shapes.",
                ],
                signals={**base_signals, "column_name_match": True, "text_ratio": text_ratio},
            )
        return DetectionResult(
            detected_type=ClassificationCategory.ADDRESS,
            confidence=62.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_ADDRESS_LOW_SHAPE_SUPPORT",
            detection_method="name_and_shape",
            reasons=[
                f"Column name '{inp.column_name}' indicates an address, but text-shape prevalence is limited ({_pct_text(text_count, non_null)}).",
            ],
            signals={**base_signals, "column_name_match": True, "text_ratio": text_ratio},
        )

    # 7. Financial data (differentiating restricted accounts, personal compensation, and commercial amounts).
    if col_norm in _HIGH_SENSITIVITY_FINANCIAL_NAMES:
        if numeric_ratio >= 0.60 or code_id_ratio >= 0.60:
            return DetectionResult(
                detected_type=ClassificationCategory.FINANCIAL_DATA,
                confidence=92.0,
                is_uncertain=False,
                requires_review=False,
                rule_id="RULE_FINANCIAL_RESTRICTED_ACCOUNT",
                detection_method="name_and_shape",
                financial_subtype="account_or_card",
                reasons=[
                    f"Column name '{inp.column_name}' indicates sensitive financial account or card information.",
                    f"{_pct_text(numeric_count + code_id_count, non_null)} match numeric/account-style shapes.",
                ],
                signals={**base_signals, "financial_subtype": "account_or_card", "numeric_ratio": numeric_ratio},
            )
        return DetectionResult(
            detected_type=ClassificationCategory.FINANCIAL_DATA,
            confidence=65.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_FINANCIAL_ACCOUNT_UNCERTAIN",
            detection_method="name_and_shape",
            financial_subtype="account_or_card",
            reasons=[
                f"Column name '{inp.column_name}' suggests sensitive financial data, but format consistency is below threshold.",
            ],
            signals={**base_signals, "financial_subtype": "account_or_card", "numeric_ratio": numeric_ratio},
        )

    if col_norm in _PERSONAL_FINANCIAL_NAMES:
        if numeric_ratio >= 0.80:
            return DetectionResult(
                detected_type=ClassificationCategory.FINANCIAL_DATA,
                confidence=93.0,
                is_uncertain=False,
                requires_review=False,
                rule_id="RULE_FINANCIAL_COMPENSATION",
                detection_method="name_shape_and_context",
                financial_subtype="compensation",
                reasons=[
                    f"Column name '{inp.column_name}' indicates employee compensation/salary data.",
                    f"{_pct_text(numeric_count, non_null)} match numeric values.",
                ],
                signals={**base_signals, "financial_subtype": "compensation", "numeric_ratio": numeric_ratio},
            )
        return DetectionResult(
            detected_type=ClassificationCategory.FINANCIAL_DATA,
            confidence=66.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_FINANCIAL_COMPENSATION_PARTIAL",
            detection_method="name_and_shape",
            financial_subtype="compensation",
            reasons=[
                f"Column name '{inp.column_name}' suggests compensation data, though numeric shape prevalence is {_pct_text(numeric_count, non_null)}.",
            ],
            signals={**base_signals, "financial_subtype": "compensation", "numeric_ratio": numeric_ratio},
        )

    if col_norm in _COMMERCIAL_FINANCIAL_NAMES:
        if numeric_ratio >= 0.80:
            return DetectionResult(
                detected_type=ClassificationCategory.FINANCIAL_DATA,
                confidence=84.0,
                is_uncertain=False,
                requires_review=False,
                rule_id="RULE_FINANCIAL_COMMERCIAL_AMOUNT",
                detection_method="name_and_shape",
                financial_subtype="commercial_amount",
                reasons=[
                    f"Column name '{inp.column_name}' indicates a commercial or transaction monetary amount.",
                    f"{_pct_text(numeric_count, non_null)} match numeric values.",
                ],
                signals={**base_signals, "financial_subtype": "commercial_amount", "numeric_ratio": numeric_ratio},
            )

    # 8. Uninformative / generic column names (field_01, field_02, etc.).
    if _GENERIC_COLUMN_RE.match(col_norm):
        if email_ratio >= 0.85:
            return DetectionResult(
                detected_type=ClassificationCategory.EMAIL,
                confidence=72.0,
                is_uncertain=True,
                requires_review=True,
                rule_id="RULE_GENERIC_NAME_STRONG_EMAIL_SHAPE",
                detection_method="shape_only_with_uncertainty",
                reasons=[
                    f"Column name '{inp.column_name}' is uninformative, but {_pct_text(email_count, non_null)} match the email shape.",
                    "Marked for human review because naming context is missing.",
                ],
                signals={**base_signals, "generic_column_name": True, "email_ratio": email_ratio},
            )
        if text_email_count > 0:
            return DetectionResult(
                detected_type=ClassificationCategory.FREE_TEXT_PII,
                confidence=55.0,
                is_uncertain=True,
                requires_review=True,
                rule_id="RULE_GENERIC_NAME_PARTIAL_EMAIL",
                detection_method="shape_only_with_uncertainty",
                reasons=[
                    f"Column name '{inp.column_name}' is uninformative and {_pct_text(text_email_count, non_null)} contain embedded email-like patterns.",
                    "Human review required.",
                ],
                signals={**base_signals, "generic_column_name": True, "text_email_ratio": _ratio(text_email_count, non_null)},
            )
        return DetectionResult(
            detected_type=ClassificationCategory.UNKNOWN,
            confidence=25.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_GENERIC_UNINFORMATIVE_COLUMN",
            detection_method="uncertainty_fallback",
            reasons=[
                f"Column name '{inp.column_name}' is uninformative and format distribution is mixed or ambiguous.",
                "Refusing to invent a PII classification; human investigation required.",
            ],
            signals={**base_signals, "generic_column_name": True},
        )

    # 9. Free-text / partial embedded PII signals (e.g., application_logs.event_details).
    if text_email_count > 0 or (email_count > 0 and email_ratio < 0.80):
        matched = text_email_count + email_count
        return DetectionResult(
            detected_type=ClassificationCategory.FREE_TEXT_PII,
            confidence=64.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_FREE_TEXT_PARTIAL_EMAIL",
            detection_method="free_text_pattern_prevalence",
            reasons=[
                f"Free-text column shows partial embedded email-like patterns in {_pct_text(matched, non_null)}.",
                "Not classified as structured EMAIL because most values do not follow an email-only format; human review required.",
            ],
            signals={
                **base_signals,
                "embedded_email_count": matched,
                "embedded_email_ratio": _ratio(matched, non_null),
            },
        )

    # 10. Semi-structured metadata / JSON / key-value payloads (e.g., application_logs.metadata).
    if col_norm in _SEMI_STRUCTURED_TEXT_NAMES or semi_structured_ratio >= 0.40:
        return DetectionResult(
            detected_type=ClassificationCategory.FREE_TEXT_PII,
            confidence=55.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_SEMI_STRUCTURED_REVIEW",
            detection_method="structure_ambiguity_check",
            reasons=[
                f"Column '{inp.column_name}' contains semi-structured or free-text records "
                f"(JSON/key-value: {_pct_text(json_count + kv_count, non_null)}).",
                "Aggregate shape statistics cannot guarantee absence of nested PII; human review required.",
            ],
            signals={
                **base_signals,
                "json_object_ratio": _ratio(json_count, non_null),
                "key_value_ratio": _ratio(kv_count, non_null),
            },
        )

    # 11. Date information.
    if col_norm in _BIRTH_DATE_NAMES:
        return DetectionResult(
            detected_type=ClassificationCategory.DATE_INFORMATION,
            confidence=92.0 if date_ratio >= 0.70 else 65.0,
            is_uncertain=date_ratio < 0.70,
            requires_review=date_ratio < 0.70,
            rule_id="RULE_DATE_OF_BIRTH",
            detection_method="name_and_shape",
            is_birth_date=True,
            reasons=[
                f"Column name '{inp.column_name}' indicates date of birth.",
                f"{_pct_text(date_count, non_null)} match date/timestamp formats.",
            ],
            signals={**base_signals, "date_ratio": date_ratio, "is_birth_date": True},
        )

    if _DATE_NAME_RE.search(col_norm) and date_ratio >= 0.70:
        return DetectionResult(
            detected_type=ClassificationCategory.DATE_INFORMATION,
            confidence=90.0,
            is_uncertain=False,
            requires_review=False,
            rule_id="RULE_OPERATIONAL_DATE",
            detection_method="name_and_shape",
            reasons=[
                f"Column name '{inp.column_name}' indicates an operational date or timestamp.",
                f"{_pct_text(date_count, non_null)} match date/timestamp formats.",
            ],
            signals={**base_signals, "date_ratio": date_ratio},
        )

    # 12. Organizational / categorical / coarse location data (explicitly NOT PERSON_NAME).
    if col_norm in _ORGANIZATIONAL_NAMES:
        score = 86.0 if (inp.distinct_count <= max(25, int(non_null * 0.5)) or text_ratio >= 0.70) else 76.0
        reasons = [
            f"Column name '{inp.column_name}' indicates organizational, operational, or coarse location metadata.",
            "Not classified as PERSON_NAME or direct identifier based on naming context and cardinality.",
        ]
        return DetectionResult(
            detected_type=ClassificationCategory.ORGANIZATIONAL_DATA,
            confidence=score,
            is_uncertain=False,
            requires_review=False,
            rule_id="RULE_ORGANIZATIONAL_DATA",
            detection_method="name_and_cardinality",
            reasons=reasons,
            signals={**base_signals, "column_name_match": True, "distinct_count": inp.distinct_count},
        )

    # 13. Ambiguous 16-digit column WITHOUT identity OR order context — never auto-label as NATIONAL_ID!
    if digits_16_ratio >= 0.80:
        return DetectionResult(
            detected_type=ClassificationCategory.UNKNOWN,
            confidence=40.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_AMBIGUOUS_16_DIGIT_IDENTIFIER",
            detection_method="uncertainty_guard",
            reasons=[
                f"{_pct_text(digits_16_count, non_null)} match a 16-digit numeric shape, "
                "but column and source context do not distinguish between a national ID and an internal identifier.",
                "Refusing to assert NATIONAL_ID on digit length alone; human review required.",
            ],
            signals={**base_signals, "digits_16_ratio": digits_16_ratio},
        )

    # 14. Weak standalone email/phone shapes without corroborating column name.
    if email_ratio >= 0.85:
        return DetectionResult(
            detected_type=ClassificationCategory.EMAIL,
            confidence=72.0,
            is_uncertain=True,
            requires_review=True,
            rule_id="RULE_EMAIL_SHAPE_ONLY",
            detection_method="shape_only_with_uncertainty",
            reasons=[
                f"{_pct_text(email_count, non_null)} match the email shape, but column name '{inp.column_name}' does not corroborate it.",
                "Flagged for human review.",
            ],
            signals={**base_signals, "column_name_match": False, "email_ratio": email_ratio},
        )

    # 15. Final conservative fallback.
    return DetectionResult(
        detected_type=ClassificationCategory.UNKNOWN,
        confidence=30.0,
        is_uncertain=True,
        requires_review=True,
        rule_id="RULE_INSUFFICIENT_EVIDENCE",
        detection_method="uncertainty_fallback",
        reasons=[
            f"Available naming and aggregate profiling signals for '{inp.column_name}' are insufficient to assign a reliable category.",
            "Flagged for human review.",
        ],
        signals=base_signals,
    )
