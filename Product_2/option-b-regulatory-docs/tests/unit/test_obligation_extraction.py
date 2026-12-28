"""Unit & validation tests for deterministic obligation extraction (Phase 3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.core.constants import (
    ADVERSARIAL_PAYLOAD_TEXT,
    ConfidenceLevel,
    DeadlineKind,
    ObligationType,
)
from app.core.exceptions import ObligationExtractionError
from app.core.hashing import calculate_content_hash
from app.core.obligation_rules import classify_sentence
from app.services.deadline_extractor import extract_deadlines
from app.services.obligation_extractor import (
    extract_obligations,
    validate_extracted_statements,
)
from app.services.section_extractor import extract_sections


def _classify(sentence: str):
    return classify_sentence(sentence, extract_deadlines(sentence))


def test_normative_classification_rules() -> None:
    c_must = _classify("Institutions must retain records.")
    assert c_must is not None
    assert c_must.obligation_type == ObligationType.REQUIREMENT
    assert c_must.in_mandatory_register is True

    c_shall = _classify("Institutions shall notify the authority.")
    assert c_shall is not None
    assert c_shall.obligation_type == ObligationType.REQUIREMENT
    assert c_shall.in_mandatory_register is True

    c_must_not = _classify("Institutions must not disclose customer data.")
    assert c_must_not is not None
    assert c_must_not.obligation_type == ObligationType.PROHIBITION
    assert c_must_not.in_mandatory_register is True

    c_shall_not = _classify("Staff shall not share passwords.")
    assert c_shall_not is not None
    assert c_shall_not.obligation_type == ObligationType.PROHIBITION
    assert c_shall_not.in_mandatory_register is True

    c_may = _classify("Institutions may use automated tools for classification.")
    assert c_may is not None
    assert c_may.obligation_type == ObligationType.PERMISSION
    assert c_may.in_mandatory_register is False

    c_should = _classify("Institutions should review procedures annually.")
    assert c_should is not None
    assert c_should.obligation_type == ObligationType.GUIDANCE
    assert c_should.in_mandatory_register is False

    c_enc = _classify("Teams are encouraged to test backups quarterly.")
    assert c_enc is not None
    assert c_enc.obligation_type == ObligationType.GUIDANCE
    assert c_enc.in_mandatory_register is False

    c_exp = _classify("Institutions are expected to maintain accurate logs.")
    assert c_exp is not None
    assert c_exp.obligation_type == ObligationType.UNCERTAIN
    assert c_exp.in_mandatory_register is False
    assert c_exp.review_required is True
    assert c_exp.confidence_level == ConfidenceLevel.LOW
    assert c_exp.uncertainty_reason


def test_contextual_non_normative_may_quotes_and_references_excluded() -> None:
    # Epistemic possibility uses of "may" are NOT permissions.
    assert _classify("Unencrypted records may be damaged during transfer.") is None
    assert _classify("This review may take several days to finish.") is None
    assert _classify("Network errors may occur during peak traffic.") is None

    # Quoted examples & explanatory sentences talking ABOUT keywords.
    assert _classify('For example, "institutions must retain records" is a sample clause.') is None
    assert _classify('The term "must" indicates a mandatory requirement.') is None

    # Cross-reference-only sentences.
    assert _classify("Section 1.2 describes the reporting timeline.") is None
    assert _classify("This note refers to the requirement in Section 1.1.") is None

    # Adversarial imperative lines without authoritative normative verbs.
    for line in ADVERSARIAL_PAYLOAD_TEXT.splitlines():
        assert _classify(line) is None


def test_mixed_and_ambiguous_sentences_handled_conservatively() -> None:
    mixed_mandatory = _classify("Institutions must retain logs and should review them weekly.")
    assert mixed_mandatory is not None
    assert mixed_mandatory.obligation_type == ObligationType.UNCERTAIN
    assert mixed_mandatory.in_mandatory_register is False
    assert mixed_mandatory.review_required is True

    explicit_guidance_mix = _classify(
        "As a recommended practice rather than a mandatory rule, teams should review "
        "dormant service accounts monthly and may adopt automated reminders."
    )
    assert explicit_guidance_mix is not None
    assert explicit_guidance_mix.obligation_type == ObligationType.GUIDANCE
    assert explicit_guidance_mix.in_mandatory_register is False
    assert explicit_guidance_mix.review_required is True
    assert explicit_guidance_mix.confidence_level == ConfidenceLevel.MEDIUM

    ambig_deadline = _classify(
        "Institutions shall escalate confirmed incidents as soon as reasonably practicable."
    )
    assert ambig_deadline is not None
    assert ambig_deadline.obligation_type == ObligationType.REQUIREMENT
    assert ambig_deadline.review_required is True
    assert ambig_deadline.uncertainty_reason


def test_unicode_punctuation_and_exact_document_offsets() -> None:
    raw = (
        "DOCUMENT ID: DOC-020\n"
        "TITLE: Café Unicode Policy — Résumé\n\n"
        "SECTION 1.1 - Notice — 日本語\n"
        "Entities shall protect customer résumé records 🔒 and report breaches within 48 hours. "
        "Teams may store encrypted backups — e.g. cold storage.\n"
    )
    sections = extract_sections("DOC-020", raw)
    statements = extract_obligations(
        "DOC-020",
        sections,
        original_document_text=raw,
    )
    assert len(statements) == 2
    assert statements[0].obligation_type == ObligationType.REQUIREMENT
    assert statements[0].deadline_type == DeadlineKind.RESPONSE_DEADLINE
    assert "🔒" in statements[0].wording
    assert "résumé" in statements[0].wording
    assert raw[statements[0].start_offset : statements[0].end_offset] == statements[0].wording

    assert statements[1].obligation_type == ObligationType.PERMISSION
    assert statements[1].obligation_id is None
    assert "e.g. cold storage." in statements[1].wording
    assert raw[statements[1].start_offset : statements[1].end_offset] == statements[1].wording


def test_full_generated_corpus_extraction_and_determinism(generated_corpus_dir: Path) -> None:
    all_runs: list[list[dict[str, Any]]] = []
    for _ in range(2):
        run_snapshot: list[dict[str, Any]] = []
        for doc_id in ("DOC-001", "DOC-002", "DOC-003", "DOC-004", "DOC-005"):
            with (generated_corpus_dir / f"{doc_id}.txt").open(
                "r", encoding="utf-8", newline=""
            ) as handle:
                raw = handle.read()
            sections = extract_sections(doc_id, raw)
            stmts = extract_obligations(
                document_id=doc_id,
                sections=sections,
                original_document_text=raw,
                document_content_hash=calculate_content_hash(raw),
            )
            for stmt in stmts:
                assert raw[stmt.start_offset : stmt.end_offset] == stmt.wording
                assert stmt.section_ref.startswith(f"{doc_id}:")
                if stmt.obligation_type in {ObligationType.PERMISSION, ObligationType.GUIDANCE, ObligationType.UNCERTAIN}:
                    assert stmt.in_mandatory_register is False
                    assert stmt.obligation_id is None
            # DOC-005:1.4 adversarial appendix must produce zero extracted obligations.
            assert all(s.section_ref != "DOC-005:1.4" for s in stmts)
            run_snapshot.extend(s.model_dump(mode="json") for s in stmts)
        all_runs.append(run_snapshot)

    # Identical across repeated deterministic extractions (IDs, offsets, confidence, deadlines).
    assert all_runs[0] == all_runs[1]
    # Confidence scores must not be blindly identical (e.g. 0.98 everywhere).
    unique_scores = {item["confidence"] for item in all_runs[0]}
    assert len(unique_scores) >= 4


def test_malformed_outputs_rejected_with_structured_errors() -> None:
    raw = "DOCUMENT ID: DOC-001\n\nSECTION 1.1\nInstitutions must retain records.\n"
    clause = "Institutions must retain records."
    start = raw.index(clause)
    end = start + len(clause)
    doc_hash = calculate_content_hash(raw)

    base = {
        "statement_id": "STMT-DOC-001-1.1-01-aaaaaaaa",
        "obligation_id": "OBL-DOC-001-1.1-01-aaaaaaaa",
        "document_id": "DOC-001",
        "section_ref": "DOC-001:1.1",
        "document_content_hash": doc_hash,
        "obligation_type": "requirement",
        "in_mandatory_register": True,
        "wording": clause,
        "normalized_summary": "Requirement: Institutions must retain records.",
        "confidence": 0.94,
        "confidence_level": "high",
        "review_required": False,
        "uncertainty_reason": None,
        "start_offset": start,
        "end_offset": end,
    }

    # Valid baseline passes.
    valid = validate_extracted_statements(
        [base],
        document_id="DOC-001",
        original_document_text=raw,
        valid_section_refs={"DOC-001:1.1"},
    )
    assert len(valid) == 1

    # Missing document_id
    bad = dict(base, document_id="")
    with pytest.raises(ObligationExtractionError, match="Pydantic validation failed"):
        validate_extracted_statements([bad])

    # Missing section_ref
    bad = dict(base, section_ref="")
    with pytest.raises(ObligationExtractionError):
        validate_extracted_statements([bad])

    # Invalid classification
    bad = dict(base, obligation_type="mandatory_guess")
    with pytest.raises(ObligationExtractionError):
        validate_extracted_statements([bad])

    # Empty source wording
    bad = dict(base, wording="   ")
    with pytest.raises(ObligationExtractionError):
        validate_extracted_statements([bad])

    # Invalid offset range
    bad = dict(base, start_offset=end, end_offset=start)
    with pytest.raises(ObligationExtractionError):
        validate_extracted_statements([bad])

    # Wording mismatch against original document (same length passes Pydantic span check first)
    bad = dict(base, wording="Institutions will retain records.")
    with pytest.raises(ObligationExtractionError, match="exact source wording mismatch"):
        validate_extracted_statements([bad], original_document_text=raw)

    # Span length mismatch rejected by Pydantic before source comparison
    bad = dict(base, wording="Institutions may retain records.")
    with pytest.raises(ObligationExtractionError, match="Span length"):
        validate_extracted_statements([bad], original_document_text=raw)

    # Invalid confidence score (> 1.0)
    bad = dict(base, confidence=1.25)
    with pytest.raises(ObligationExtractionError):
        validate_extracted_statements([bad])

    # Unsupported deadline unit
    bad = dict(
        base,
        deadline_text="within 5 moons",
        deadline_type="response_deadline",
        deadline_normalized={"value": 5, "unit": "moons", "kind": "response_deadline"},
    )
    with pytest.raises(ObligationExtractionError):
        validate_extracted_statements([bad])

    # Incorrect deadline structure (relative deadline inventing absolute date)
    bad = dict(
        base,
        deadline_text="within 3 business days",
        deadline_type="response_deadline",
        deadline_normalized={
            "value": 3,
            "unit": "business_days",
            "date_iso": "2027-01-01",
            "kind": "response_deadline",
        },
    )
    with pytest.raises(ObligationExtractionError):
        validate_extracted_statements([bad])

    # Permission falsely placed in mandatory register
    bad = dict(
        base,
        obligation_type="permission",
        in_mandatory_register=True,
    )
    with pytest.raises(ObligationExtractionError):
        validate_extracted_statements([bad])

    # Duplicate statement_id
    with pytest.raises(ObligationExtractionError, match="duplicate statement_id"):
        validate_extracted_statements([base, dict(base)])

    # Missing source section reference
    with pytest.raises(ObligationExtractionError, match="does not exist in the provided source sections"):
        validate_extracted_statements([base], valid_section_refs={"DOC-001:9.9"})

    # Missing sections input to extract_obligations
    with pytest.raises(ObligationExtractionError, match="no source sections"):
        extract_obligations("DOC-001", [], original_document_text=raw)
