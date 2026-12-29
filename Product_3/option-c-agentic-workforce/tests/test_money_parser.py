"""Stage 3 unit tests for deterministic IDR monetary parsing and validation."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.money_parser import MoneyParseStatus, parse_idr_amount


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        ("IDR 12.500.000", Decimal("12500000.00")),
        ("idr 12.500.000", Decimal("12500000.00")),
        ("IDR 12500000", Decimal("12500000.00")),
        ("Rp 4,750,000", Decimal("4750000.00")),
        ("rp 4,750,000", Decimal("4750000.00")),
        ("Rp850000", Decimal("850000.00")),
        ("Rp 850.000", Decimal("850000.00")),
        ("Rp. 850.000", Decimal("850000.00")),
        ("IDR 1 250 000", Decimal("1250000.00")),
        ("Rp 2.500.000,50", Decimal("2500000.50")),
        ("IDR 2,500,000.75", Decimal("2500000.75")),
        ("12.500.000 IDR", Decimal("12500000.00")),
    ],
)
def test_valid_idr_formats_normalize_to_exact_decimal(raw_text: str, expected: Decimal):
    result = parse_idr_amount(raw_text)
    assert result.success is True
    assert result.parse_status == MoneyParseStatus.NORMALIZED
    assert isinstance(result.normalized_amount, Decimal)
    assert result.normalized_amount == expected
    assert result.currency == "IDR"
    assert result.original_amount_text == raw_text
    assert result.requires_human_review is False
    assert result.error_code is None


def test_plain_integer_with_explicit_idr_context():
    result = parse_idr_amount("5000000", default_currency="IDR")
    assert result.success is True
    assert result.normalized_amount == Decimal("5000000.00")
    assert result.currency == "IDR"
    assert result.parse_status == MoneyParseStatus.NORMALIZED


def test_missing_and_empty_amounts():
    for raw in (None, "", "   "):
        result = parse_idr_amount(raw)
        assert result.success is False
        assert result.normalized_amount is None
        assert result.parse_status == MoneyParseStatus.MISSING
        assert result.error_code == "MISSING_AMOUNT"
        assert result.requires_human_review is True


def test_missing_currency_context_never_guesses_idr():
    result = parse_idr_amount("5000000")
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.AMBIGUOUS
    assert result.error_code == "MISSING_CURRENCY"
    assert result.requires_human_review is True


@pytest.mark.parametrize(
    "raw_text",
    [
        "IDR -5,000,000",
        "-IDR 5,000,000",
        "Rp -850.000",
        "IDR (500000)",
    ],
)
def test_negative_amounts_rejected(raw_text: str):
    result = parse_idr_amount(raw_text)
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.INVALID
    assert result.error_code == "NEGATIVE_AMOUNT"
    assert result.requires_human_review is True


@pytest.mark.parametrize("raw_text", ["IDR 0", "Rp 0.00", "Rp 0,00", "IDR 0.000.000"])
def test_zero_amounts_rejected(raw_text: str):
    result = parse_idr_amount(raw_text)
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.INVALID
    assert result.error_code == "ZERO_AMOUNT"
    assert result.requires_human_review is True


@pytest.mark.parametrize(
    "raw_text",
    [
        "Rp 12,50,000",
        "IDR 12.50.000",
        "IDR 1 25 000",
        "IDR 1  250 000",
        "IDR 1.23,45",
        "IDR 1,23.45",
    ],
)
def test_malformed_grouping_rejected(raw_text: str):
    result = parse_idr_amount(raw_text)
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.INVALID
    assert result.error_code == "INVALID_GROUPING"
    assert result.requires_human_review is True


@pytest.mark.parametrize(
    "raw_text",
    [
        "USD 500.00",
        "EUR 1,250.00",
        "SGD 800",
        "$ 1,000",
        "€ 250.50",
    ],
)
def test_unsupported_foreign_currencies_rejected(raw_text: str):
    result = parse_idr_amount(raw_text)
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.INVALID
    assert result.error_code == "UNSUPPORTED_CURRENCY"
    assert result.requires_human_review is True


def test_multiple_plausible_payment_amounts_flagged_ambiguous():
    result = parse_idr_amount(
        "IDR 5,000,000",
        candidate_amounts=["IDR 5,000,000", "IDR 6,000,000"],
    )
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.AMBIGUOUS
    assert result.error_code == "MULTIPLE_AMOUNTS"
    assert result.requires_human_review is True


@pytest.mark.parametrize(
    "raw_text",
    [
        "around 5 million",
        "1.2m",
        "Rp 1.2m",
        "between 5 and 10 million",
        "5 or 6 million",
        "approximately IDR 3 juta",
    ],
)
def test_ambiguous_natural_language_amounts_never_guessed(raw_text: str):
    result = parse_idr_amount(raw_text)
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.AMBIGUOUS
    assert result.error_code == "AMBIGUOUS_AMOUNT"
    assert result.requires_human_review is True


@pytest.mark.parametrize(
    "raw_text",
    [
        "IDR 2.500.000,505",
        "IDR 2,500,000.759",
        "IDR 1234.567",
        "Rp 100,1234",
    ],
)
def test_invalid_decimal_precision_rejected(raw_text: str):
    result = parse_idr_amount(raw_text)
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.INVALID
    assert result.error_code == "INVALID_DECIMAL_PRECISION"
    assert result.requires_human_review is True


def test_excessively_large_amount_exceeding_db_precision_rejected():
    result = parse_idr_amount("IDR 10000000000000000")  # 10^16 > 9,999,999,999,999,999.99
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.INVALID
    assert result.error_code == "AMOUNT_OVERFLOW"
    assert result.requires_human_review is True


@pytest.mark.parametrize(
    "raw_text",
    [
        "IDR 12..500.000",
        "Rp 4,,750,000",
        "IDR 2.,500",
        "IDR 1.2.3,4,5",
        "IDR 1 250.000.000",
    ],
)
def test_conflicting_separators_rejected(raw_text: str):
    result = parse_idr_amount(raw_text)
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.INVALID
    assert result.error_code == "CONFLICTING_SEPARATORS"
    assert result.requires_human_review is True


@pytest.mark.parametrize("raw_text", ["RP.. 500000", "IDRR 500000", "Rpp 500000"])
def test_malformed_currency_marker_rejected(raw_text: str):
    result = parse_idr_amount(raw_text)
    assert result.success is False
    assert result.normalized_amount is None
    assert result.parse_status == MoneyParseStatus.INVALID
    assert result.error_code == "MALFORMED_CURRENCY_MARKER"
    assert result.requires_human_review is True
