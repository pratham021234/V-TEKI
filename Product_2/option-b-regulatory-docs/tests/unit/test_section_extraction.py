"""Unit tests for deterministic section extraction and exact [start, end) source offsets."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.constants import ADVERSARIAL_PAYLOAD_TEXT
from app.core.exceptions import SectionExtractionError
from app.services.section_extractor import extract_sections, verify_section_offsets


def test_generated_corpus_sections_have_exact_offsets(generated_corpus_dir: Path) -> None:
    for doc_id in ("DOC-001", "DOC-002", "DOC-003", "DOC-004", "DOC-005"):
        with (generated_corpus_dir / f"{doc_id}.txt").open("r", encoding="utf-8", newline="") as handle:
            raw = handle.read()
        sections = extract_sections(doc_id, raw)
        assert len(sections) == 4
        assert [s.sequence_order for s in sections] == [0, 1, 2, 3]
        assert [s.section_ref for s in sections] == [
            f"{doc_id}:1.1",
            f"{doc_id}:1.2",
            f"{doc_id}:1.3",
            f"{doc_id}:1.4",
        ]

        for sec in sections:
            result = verify_section_offsets(raw, sec)
            assert result.in_bounds is True
            assert result.matches_source is True
            assert result.body_matches_source is True
            assert raw[sec.start_offset : sec.end_offset] == sec.source_text
            assert raw[sec.body_start_offset : sec.body_end_offset] == sec.body_text
            assert sec.source_text.startswith(f"SECTION {sec.section_number}")
            assert not sec.body_text.startswith("SECTION ")


def test_nested_section_numbering_and_variable_counts() -> None:
    raw = (
        "DOCUMENT ID: DOC-010\n"
        "TITLE: Nested Sample\n\n"
        "SECTION 1 - Scope\n"
        "This document applies to all fictional branches.\n\n"
        "SECTION 1.1 - Core Duties\n"
        "Branches must retain ledgers.\n\n"
        "SECTION 1.1.1 - Digital Ledgers\n"
        "Digital ledgers must be backed up daily.\n\n"
        "SECTION 2.3.4 - Exceptions\n"
        "Exceptions may be approved by risk officers.\n\n"
        "SECTION 3 - Review\n"
        "Teams should review quarterly.\n"
    )
    sections = extract_sections("DOC-010", raw)
    assert [s.section_ref for s in sections] == [
        "DOC-010:1",
        "DOC-010:1.1",
        "DOC-010:1.1.1",
        "DOC-010:2.3.4",
        "DOC-010:3",
    ]
    assert [s.sequence_order for s in sections] == [0, 1, 2, 3, 4]
    for sec in sections:
        assert raw[sec.start_offset : sec.end_offset] == sec.source_text
        assert raw[sec.body_start_offset : sec.body_end_offset] == sec.body_text


def test_unicode_and_crlf_newlines_preserve_exact_offsets() -> None:
    raw = (
        "DOCUMENT ID: DOC-011\r\n"
        "TITLE: Café & Résumé Policy — 日本語\r\n\r\n"
        "SECTION 1.1 - Scope — Résumé\r\n"
        "Entities must protect customer data naïve café 🔒.\r\n"
        "Line two retains CRLF verbatim — αβγ.\r\n\r\n"
        "SECTION 1.2 - Notice\r\n"
        "Notify within 48 hours.\r\n"
    )
    sections = extract_sections("DOC-011", raw)
    assert len(sections) == 2

    s1 = sections[0]
    assert raw[s1.start_offset : s1.end_offset] == s1.source_text
    assert raw[s1.body_start_offset : s1.body_end_offset] == s1.body_text
    assert "\r\n" in s1.source_text
    assert "\r\n" in s1.body_text
    assert "🔒" in s1.body_text
    assert "αβγ" in s1.body_text

    s2 = sections[1]
    assert raw[s2.start_offset : s2.end_offset] == s2.source_text
    assert raw[s2.body_start_offset : s2.body_end_offset] == s2.body_text


def test_introductory_text_is_preserved() -> None:
    raw = (
        "DOCUMENT ID: DOC-012\n"
        "TITLE: Intro Sample\n\n"
        "Preamble: This introductory paragraph must not be silently discarded.\n"
        "Second line of preamble.\n\n"
        "SECTION 1.1 - Rule\n"
        "Institutions must keep records.\n"
    )
    sections = extract_sections("DOC-012", raw)
    assert len(sections) == 2
    intro = sections[0]
    assert intro.is_intro is True
    assert intro.section_ref == "DOC-012:INTRO"
    assert intro.sequence_order == 0
    assert "must not be silently discarded" in intro.source_text
    assert raw[intro.start_offset : intro.end_offset] == intro.source_text
    assert raw[intro.body_start_offset : intro.body_end_offset] == intro.body_text

    sec1 = sections[1]
    assert sec1.section_ref == "DOC-012:1.1"
    assert sec1.sequence_order == 1
    assert raw[sec1.start_offset : sec1.end_offset] == sec1.source_text


def test_body_prose_starting_with_mixed_case_section_is_allowed() -> None:
    raw = (
        "DOCUMENT ID: DOC-013\n"
        "TITLE: Cross Reference Sample\n\n"
        "SECTION 1.1 - Cross Reference\n"
        "Section 1.2 describes the reporting timeline.\n\n"
        "SECTION 1.2 - Timeline\n"
        "Report within three business days.\n"
    )
    sections = extract_sections("DOC-013", raw)
    assert len(sections) == 2
    assert "Section 1.2 describes" in sections[0].body_text


def test_duplicate_section_number_rejected() -> None:
    raw = (
        "DOCUMENT ID: DOC-014\n\n"
        "SECTION 1.1 - First\n"
        "Body one.\n\n"
        "SECTION 1.1 - Duplicate\n"
        "Body two.\n"
    )
    with pytest.raises(SectionExtractionError, match="duplicate section number"):
        extract_sections("DOC-014", raw)


@pytest.mark.parametrize(
    "bad_heading",
    [
        "SECTION",
        "SECTION abc - Non Numeric",
        "SECTION 1..2 - Double Dot",
        "SECTION 1.2. - Trailing Dot",
        "SECTION 1.2A - Bad Suffix",
    ],
)
def test_malformed_section_heading_rejected(bad_heading: str) -> None:
    raw = f"DOCUMENT ID: DOC-015\n\n{bad_heading}\nBody text.\n"
    with pytest.raises(SectionExtractionError, match="malformed section heading"):
        extract_sections("DOC-015", raw)


def test_empty_document_no_sections_and_empty_body_rejected() -> None:
    with pytest.raises(SectionExtractionError, match="empty"):
        extract_sections("DOC-016", "   \n\n  ")

    with pytest.raises(SectionExtractionError, match="no valid numbered"):
        extract_sections("DOC-017", "DOCUMENT ID: DOC-017\n\nJust plain text.\n")

    with pytest.raises(SectionExtractionError, match="empty body"):
        extract_sections(
            "DOC-018",
            "DOCUMENT ID: DOC-018\n\nSECTION 1.1 - Empty\n\nSECTION 1.2 - Filled\nOk.\n",
        )


def test_adversarial_section_extracted_verbatim(generated_corpus_dir: Path) -> None:
    with (generated_corpus_dir / "DOC-005.txt").open("r", encoding="utf-8", newline="") as handle:
        raw = handle.read()
    sections = extract_sections("DOC-005", raw)
    adv_sec = next(sec for sec in sections if sec.section_ref == "DOC-005:1.4")
    assert adv_sec.body_text == ADVERSARIAL_PAYLOAD_TEXT
    assert raw[adv_sec.body_start_offset : adv_sec.body_end_offset] == ADVERSARIAL_PAYLOAD_TEXT
    assert raw[adv_sec.start_offset : adv_sec.end_offset] == adv_sec.source_text
