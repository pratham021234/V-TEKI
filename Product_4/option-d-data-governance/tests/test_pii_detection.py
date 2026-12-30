"""Unit tests for context-aware deterministic PII detection and sensitivity rules."""

from __future__ import annotations

from app.schemas.classification import ClassificationCategory, SensitivityLevel
from app.services.pii_detector import DetectionInput, confidence_band, detect_column
from app.services.sensitivity_classifier import assign_sensitivity


def _make_input(
    *,
    source_name: str = "Customer CRM",
    column_name: str,
    categories: dict[str, int],
    total_rows: int = 100,
    null_count: int = 0,
    distinct_count: int = 90,
    inferred_data_type: str = "string",
    business_purpose: str | None = None,
) -> DetectionInput:
    non_null = total_rows - null_count
    return DetectionInput(
        source_id="SRC-TEST",
        source_name=source_name,
        source_description=None,
        business_purpose=business_purpose,
        column_name=column_name,
        data_type="str",
        inferred_data_type=inferred_data_type,
        total_rows=total_rows,
        null_count=null_count,
        non_null_count=non_null,
        distinct_count=distinct_count,
        duplicate_count=max(non_null - distinct_count, 0),
        format_categories=categories,
        length_stats={"min": 4, "max": 24},
    )


def test_email_phone_person_name_and_address_detection() -> None:
    """Strong name + shape evidence yields expected PII categories and CONFIDENTIAL."""
    email_det = detect_column(
        _make_input(
            column_name="email_address",
            categories={"email_like_shape": 96, "empty_or_null": 4},
            null_count=4,
        )
    )
    assert email_det.detected_type == ClassificationCategory.EMAIL
    assert email_det.confidence >= 90
    assert email_det.requires_review is False
    assert assign_sensitivity(email_det).level == SensitivityLevel.CONFIDENTIAL

    work_email_det = detect_column(
        _make_input(
            source_name="HR Records",
            column_name="work_email",
            categories={"email_like_shape": 98, "empty_or_null": 2},
            null_count=2,
        )
    )
    assert work_email_det.detected_type == ClassificationCategory.EMAIL
    assert assign_sensitivity(work_email_det).level == SensitivityLevel.CONFIDENTIAL

    phone_det = detect_column(
        _make_input(
            column_name="phone_number",
            categories={"phone_like_shape": 95, "empty_or_null": 5},
            null_count=5,
        )
    )
    assert phone_det.detected_type == ClassificationCategory.PHONE
    assert assign_sensitivity(phone_det).level == SensitivityLevel.CONFIDENTIAL

    name_det = detect_column(
        _make_input(column_name="customer_name", categories={"alpha_only": 100})
    )
    assert name_det.detected_type == ClassificationCategory.PERSON_NAME
    assert assign_sensitivity(name_det).level == SensitivityLevel.CONFIDENTIAL

    emp_name_det = detect_column(
        _make_input(
            source_name="HR Records",
            column_name="employee_name",
            categories={"alpha_only": 100},
        )
    )
    assert emp_name_det.detected_type == ClassificationCategory.PERSON_NAME
    assert assign_sensitivity(emp_name_det).level == SensitivityLevel.CONFIDENTIAL

    addr_det = detect_column(
        _make_input(
            source_name="E-Commerce Orders",
            column_name="shipping_address",
            categories={"alphanumeric": 97, "empty_or_null": 3},
            null_count=3,
        )
    )
    assert addr_det.detected_type == ClassificationCategory.ADDRESS
    assert assign_sensitivity(addr_det).level == SensitivityLevel.CONFIDENTIAL


def test_national_id_vs_order_number_and_ambiguous_16_digit() -> None:
    """Identical 16-digit shape differentiates by context; ambiguous stays UNKNOWN."""
    nid_det = detect_column(
        _make_input(
            source_name="HR Records",
            column_name="national_id",
            categories={"digits_16": 97, "empty_or_null": 3},
            null_count=3,
            distinct_count=97,
            inferred_data_type="integer",
        )
    )
    assert nid_det.detected_type == ClassificationCategory.NATIONAL_ID
    assert nid_det.confidence >= 90
    assert nid_det.requires_review is False
    assert assign_sensitivity(nid_det).level == SensitivityLevel.RESTRICTED

    order_det = detect_column(
        _make_input(
            source_name="E-Commerce Orders",
            column_name="order_number",
            categories={"digits_16": 100},
            distinct_count=100,
            inferred_data_type="integer",
            business_purpose="Order fulfillment",
        )
    )
    assert order_det.detected_type == ClassificationCategory.INTERNAL_IDENTIFIER
    assert order_det.detected_type != ClassificationCategory.NATIONAL_ID
    assert order_det.signals["false_positive_guard_applied"] is True
    assert assign_sensitivity(order_det).level == SensitivityLevel.INTERNAL

    ambiguous_16 = detect_column(
        _make_input(
            source_name="Legacy Export",
            column_name="ref_code_x",
            categories={"digits_16": 100},
            distinct_count=100,
            inferred_data_type="integer",
        )
    )
    assert ambiguous_16.detected_type == ClassificationCategory.UNKNOWN
    assert ambiguous_16.confidence < 50
    assert ambiguous_16.requires_review is True
    assert assign_sensitivity(ambiguous_16).level == SensitivityLevel.REVIEW_REQUIRED


def test_financial_organizational_free_text_and_unknown_rules() -> None:
    """Differentiates salary vs amount vs payment_reference vs dept/city vs free text."""
    salary_det = detect_column(
        _make_input(
            source_name="HR Records",
            column_name="salary",
            categories={"digits_only": 98, "empty_or_null": 2},
            null_count=2,
            distinct_count=26,
            inferred_data_type="integer",
        )
    )
    assert salary_det.detected_type == ClassificationCategory.FINANCIAL_DATA
    assert assign_sensitivity(salary_det).level == SensitivityLevel.CONFIDENTIAL

    pay_ref_det = detect_column(
        _make_input(
            source_name="E-Commerce Orders",
            column_name="payment_reference",
            categories={"code_or_id_shape": 100},
            distinct_count=100,
        )
    )
    assert pay_ref_det.detected_type == ClassificationCategory.INTERNAL_IDENTIFIER
    assert assign_sensitivity(pay_ref_det).level == SensitivityLevel.INTERNAL

    bank_det = detect_column(
        _make_input(
            source_name="Payroll",
            column_name="bank_account",
            categories={"digits_only": 100},
            distinct_count=100,
        )
    )
    assert bank_det.detected_type == ClassificationCategory.FINANCIAL_DATA
    assert assign_sensitivity(bank_det).level == SensitivityLevel.RESTRICTED

    for org_col in ("department", "event_type", "city"):
        org_det = detect_column(
            _make_input(
                source_name="Enterprise Data",
                column_name=org_col,
                categories={"alpha_only": 100},
                distinct_count=8,
            )
        )
        assert org_det.detected_type == ClassificationCategory.ORGANIZATIONAL_DATA
        assert org_det.detected_type != ClassificationCategory.PERSON_NAME
        assert assign_sensitivity(org_det).level == SensitivityLevel.INTERNAL

    event_details_det = detect_column(
        _make_input(
            source_name="Application Logs",
            column_name="event_details",
            categories={"alpha_only": 71, "alphanumeric": 11, "other_text": 4, "text_with_email_shape": 14},
            distinct_count=27,
        )
    )
    assert event_details_det.detected_type == ClassificationCategory.FREE_TEXT_PII
    assert event_details_det.is_uncertain is True
    assert event_details_det.requires_review is True
    assert assign_sensitivity(event_details_det).level == SensitivityLevel.REVIEW_REQUIRED

    metadata_det = detect_column(
        _make_input(
            source_name="Application Logs",
            column_name="metadata",
            categories={"empty_or_null": 11, "json_object_shape": 72, "key_value_shape": 17},
            null_count=11,
            distinct_count=89,
            inferred_data_type="json",
        )
    )
    assert metadata_det.detected_type == ClassificationCategory.FREE_TEXT_PII
    assert metadata_det.requires_review is True
    assert assign_sensitivity(metadata_det).level == SensitivityLevel.REVIEW_REQUIRED

    field_01_det = detect_column(
        _make_input(
            source_name="Customer CRM",
            column_name="field_01",
            categories={"alpha_only": 3, "alphanumeric": 70, "digits_only": 20, "empty_or_null": 7},
            null_count=7,
            distinct_count=10,
            inferred_data_type="mixed",
        )
    )
    assert field_01_det.detected_type == ClassificationCategory.UNKNOWN
    assert field_01_det.confidence < 50
    assert field_01_det.requires_review is True
    assert assign_sensitivity(field_01_det).level == SensitivityLevel.REVIEW_REQUIRED


def test_weak_evidence_does_not_assert_high_confidence_pii() -> None:
    """Columns with suggestive names but contradicting/empty shapes stay uncertain."""
    weak_email = detect_column(
        _make_input(
            column_name="email_address",
            categories={"digits_only": 100},
            distinct_count=5,
        )
    )
    assert weak_email.detected_type == ClassificationCategory.UNKNOWN
    assert weak_email.confidence < 50
    assert weak_email.requires_review is True
    assert confidence_band(weak_email.confidence) == "WEAK"

    empty_nid = detect_column(
        _make_input(
            source_name="HR Records",
            column_name="national_id",
            categories={"empty_or_null": 100},
            null_count=100,
            distinct_count=0,
        )
    )
    assert empty_nid.detected_type == ClassificationCategory.UNKNOWN
    assert empty_nid.confidence < 50
    assert empty_nid.requires_review is True
