"""Unit tests for deterministic deadline and retention-duration extraction."""

from __future__ import annotations

from datetime import date

import pytest

from app.core.constants import DeadlineKind, DeadlineUnit
from app.services.deadline_extractor import extract_deadlines


def test_response_deadline_business_days_word_and_digit() -> None:
    res_word = extract_deadlines("Institutions shall report within three business days of confirmation.")
    assert res_word.primary is not None
    assert res_word.primary.deadline_type == DeadlineKind.RESPONSE_DEADLINE
    assert res_word.primary.deadline_text == "within three business days"
    assert res_word.primary.deadline_normalized is not None
    assert res_word.primary.deadline_normalized.value == 3
    assert res_word.primary.deadline_normalized.unit == DeadlineUnit.BUSINESS_DAYS
    assert res_word.primary.deadline_normalized.date_iso is None
    assert res_word.primary.review_required is False

    res_digit = extract_deadlines("Submit filings within 5 business days.")
    assert res_digit.primary is not None
    assert res_digit.primary.deadline_normalized is not None
    assert res_digit.primary.deadline_normalized.value == 5
    assert res_digit.primary.deadline_normalized.unit == DeadlineUnit.BUSINESS_DAYS


def test_calendar_days_and_unqualified_days_kept_distinct() -> None:
    cal = extract_deadlines("Complete remediation within 30 calendar days.")
    assert cal.primary is not None
    assert cal.primary.deadline_normalized is not None
    assert cal.primary.deadline_normalized.value == 30
    assert cal.primary.deadline_normalized.unit == DeadlineUnit.CALENDAR_DAYS
    assert cal.has_unqualified_days is False

    unqual = extract_deadlines("Complete remediation within 10 days.")
    assert unqual.primary is not None
    assert unqual.primary.deadline_normalized is not None
    assert unqual.primary.deadline_normalized.value == 10
    assert unqual.primary.deadline_normalized.unit == DeadlineUnit.DAYS
    assert unqual.primary.review_required is True
    assert unqual.has_unqualified_days is True


def test_hours_response_deadline() -> None:
    res = extract_deadlines("Entities shall notify customers within 48 hours of confirmation.")
    assert res.primary is not None
    assert res.primary.deadline_type == DeadlineKind.RESPONSE_DEADLINE
    assert res.primary.deadline_normalized is not None
    assert res.primary.deadline_normalized.value == 48
    assert res.primary.deadline_normalized.unit == DeadlineUnit.HOURS


@pytest.mark.parametrize(
    ("sentence", "expected_date"),
    [
        ("Submit the final report no later than 15 January 2027.", date(2027, 1, 15)),
        ("Submit the final report by January 15, 2027.", date(2027, 1, 15)),
        ("Submit the final report on or before 2027-01-15.", date(2027, 1, 15)),
    ],
)
def test_absolute_dates_parsed_without_inventing_duration(
    sentence: str,
    expected_date: date,
) -> None:
    res = extract_deadlines(sentence)
    assert res.primary is not None
    assert res.primary.deadline_type == DeadlineKind.ABSOLUTE_DATE
    assert res.primary.deadline_normalized is not None
    assert res.primary.deadline_normalized.date_iso == expected_date
    assert res.primary.deadline_normalized.value is None
    assert res.primary.deadline_normalized.unit is None


def test_invalid_calendar_date_marked_ambiguous() -> None:
    res = extract_deadlines("Submit no later than 31 February 2027.")
    assert res.primary is not None
    assert res.primary.deadline_type == DeadlineKind.AMBIGUOUS
    assert res.primary.deadline_normalized is None
    assert res.primary.review_required is True
    assert res.has_ambiguous_timing is True


@pytest.mark.parametrize(
    "sentence",
    [
        "Institutions must retain records for at least five years.",
        "Financial institutions must maintain transaction records for a minimum period of five years.",
        "Records must be archived for a minimum of 7 years.",
    ],
)
def test_retention_periods_distinguished_from_response_deadlines(sentence: str) -> None:
    res = extract_deadlines(sentence)
    assert res.primary is not None
    assert res.primary.deadline_type == DeadlineKind.MINIMUM_RETENTION
    assert res.primary.deadline_normalized is not None
    assert res.primary.deadline_normalized.unit == DeadlineUnit.YEARS
    assert res.primary.deadline_normalized.date_iso is None


@pytest.mark.parametrize(
    "phrase",
    [
        "as soon as reasonably practicable",
        "without undue delay",
        "as soon as possible",
        "in a timely manner",
    ],
)
def test_ambiguous_timing_expressions_never_guessed(phrase: str) -> None:
    res = extract_deadlines(f"Institutions shall escalate the issue {phrase}.")
    assert res.primary is not None
    assert res.primary.deadline_type == DeadlineKind.AMBIGUOUS
    assert res.primary.deadline_text.lower() == phrase
    assert res.primary.deadline_normalized is None
    assert res.primary.review_required is True
    assert res.has_ambiguous_timing is True


def test_periodic_intervals_distinguished() -> None:
    res1 = extract_deadlines("System owners shall review access every 90 calendar days.")
    assert res1.primary is not None
    assert res1.primary.deadline_type == DeadlineKind.PERIODIC_INTERVAL
    assert res1.primary.deadline_normalized is not None
    assert res1.primary.deadline_normalized.value == 90
    assert res1.primary.deadline_normalized.unit == DeadlineUnit.CALENDAR_DAYS

    res2 = extract_deadlines("Teams should review procedures at least annually.")
    assert res2.primary is not None
    assert res2.primary.deadline_type == DeadlineKind.PERIODIC_INTERVAL
    assert res2.primary.deadline_normalized is not None
    assert res2.primary.deadline_normalized.value == 1
    assert res2.primary.deadline_normalized.unit == DeadlineUnit.YEARS


def test_multiple_timing_expressions_and_missing_deadline() -> None:
    multi = extract_deadlines(
        "Teams shall report incidents within 48 hours and retain logs for at least five years."
    )
    assert multi.total_matches == 2
    assert multi.primary is not None
    assert multi.primary.deadline_type == DeadlineKind.RESPONSE_DEADLINE
    assert len(multi.additional) == 1
    assert multi.additional[0].deadline_type == DeadlineKind.MINIMUM_RETENTION

    none_res = extract_deadlines("Regulated entities must protect customer records.")
    assert none_res.primary is None
    assert none_res.total_matches == 0
    assert none_res.additional == []
