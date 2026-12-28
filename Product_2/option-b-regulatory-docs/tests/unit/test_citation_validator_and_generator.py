"""Unit & DB-backed tests for 11-check citation integrity and malformed generator outputs."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import sessionmaker

from app.core.constants import ConfidenceLevel
from app.core.exceptions import AnswerGenerationError, CitationValidationError
from app.models import AuditLog, Document, DocumentSection
from app.schemas.qa import CitationItem, GeneratedAnswerPayload, QuestionRequest
from app.services.answer_generator import validate_generator_output
from app.services.authorization_service import resolve_authorization_context
from app.services.citation_validator import validate_all_citations, validate_citation
from app.services.ingestion_service import ingest_from_manifest
from scripts.seed_users import seed_demo_users


@pytest.fixture()
def ingested_env(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> Engine:
    seed_demo_users(temp_db_engine)
    ingest_from_manifest(
        manifest_path=generated_corpus_dir / "manifest.json",
        documents_dir=generated_corpus_dir,
        engine=temp_db_engine,
    )
    return temp_db_engine


def _make_valid_doc1_citation(engine: Engine) -> tuple[CitationItem, str]:
    factory = sessionmaker(bind=engine)
    with factory() as session:
        doc = session.scalar(select(Document).where(Document.document_id == "DOC-001"))
        sec = session.scalar(
            select(DocumentSection).where(DocumentSection.section_ref == "DOC-001:1.2")
        )
        assert doc is not None and sec is not None
        quote = "Institutions shall report qualifying financial reporting incidents to the Fictional Financial Standards Authority within three business days of confirmation."
        start = doc.raw_content.index(quote)
        end = start + len(quote)
        answer = f"Based on the authorized fictional documents: {doc.title} ({sec.section_ref}) states: {quote}"
        return (
            CitationItem(
                document_id=doc.document_id,
                document_title=doc.title,
                section_ref=sec.section_ref,
                start_offset=start,
                end_offset=end,
                quoted_text=quote,
                document_content_hash=doc.content_hash,
            ),
            answer,
        )


def test_valid_citation_passes_all_11_checks(ingested_env: Engine) -> None:
    cit, answer = _make_valid_doc1_citation(ingested_env)
    factory = sessionmaker(bind=ingested_env)
    with factory() as session:
        ctx = resolve_authorization_context(session, "USER-001")
        result = validate_citation(session, ctx, cit, answer)
        assert result.is_valid is True
        assert result.source_integrity_valid is True
        assert result.supports_answer_valid is True
        assert result.errors == []


def test_invalid_citations_rejected_by_validator(ingested_env: Engine) -> None:
    valid_cit, answer = _make_valid_doc1_citation(ingested_env)
    factory = sessionmaker(bind=ingested_env)
    with factory() as session:
        viewer_ctx = resolve_authorization_context(session, "USER-001")
        officer_ctx = resolve_authorization_context(session, "USER-003")

        # 1. Incorrect document ID.
        bad_doc = valid_cit.model_copy(
            update={"document_id": "DOC-999", "section_ref": "DOC-999:1.2"}
        )
        r = validate_citation(session, viewer_ctx, bad_doc, answer)
        assert r.is_valid is False
        assert "document_not_found" in r.error_codes

        # 2. Incorrect section reference.
        bad_sec = valid_cit.model_copy(update={"section_ref": "DOC-001:9.9"})
        r = validate_citation(session, viewer_ctx, bad_sec, answer)
        assert r.is_valid is False
        assert "section_not_found" in r.error_codes

        # 3. Cross-document section reference (bypass Pydantic model_validate via model_construct).
        cross_sec = CitationItem.model_construct(
            document_id="DOC-001",
            document_title=valid_cit.document_title,
            section_ref="DOC-002:1.1",
            start_offset=valid_cit.start_offset,
            end_offset=valid_cit.end_offset,
            quoted_text=valid_cit.quoted_text,
            document_content_hash=valid_cit.document_content_hash,
            source_integrity_verified=True,
            supports_answer_verified=True,
        )
        r = validate_citation(session, viewer_ctx, cross_sec, answer)
        assert r.is_valid is False
        assert "cross_document_section_reference" in r.error_codes

        # 4. Invalid negative start offset.
        neg_start = CitationItem.model_construct(
            document_id="DOC-001",
            document_title=valid_cit.document_title,
            section_ref="DOC-001:1.2",
            start_offset=-5,
            end_offset=10,
            quoted_text="Institutions sh",
            document_content_hash=valid_cit.document_content_hash,
            source_integrity_verified=True,
            supports_answer_verified=True,
        )
        r = validate_citation(session, viewer_ctx, neg_start, answer)
        assert r.is_valid is False
        assert "invalid_start_offset" in r.error_codes

        # 5. Invalid end offset (<= start).
        bad_end = CitationItem.model_construct(
            document_id="DOC-001",
            document_title=valid_cit.document_title,
            section_ref="DOC-001:1.2",
            start_offset=20,
            end_offset=20,
            quoted_text="",
            document_content_hash=valid_cit.document_content_hash,
            source_integrity_verified=True,
            supports_answer_verified=True,
        )
        r = validate_citation(session, viewer_ctx, bad_end, answer)
        assert r.is_valid is False
        assert "invalid_end_offset" in r.error_codes

        # 6. End offset beyond source length.
        oob = CitationItem.model_construct(
            document_id="DOC-001",
            document_title=valid_cit.document_title,
            section_ref="DOC-001:1.2",
            start_offset=10,
            end_offset=99999,
            quoted_text="too long",
            document_content_hash=valid_cit.document_content_hash,
            source_integrity_verified=True,
            supports_answer_verified=True,
        )
        r = validate_citation(session, viewer_ctx, oob, answer)
        assert r.is_valid is False
        assert "end_offset_out_of_bounds" in r.error_codes

        # 7. Modified quoted text (same length).
        tampered_quote = valid_cit.model_copy(
            update={"quoted_text": "X" * len(valid_cit.quoted_text)}
        )
        r = validate_citation(session, viewer_ctx, tampered_quote, answer)
        assert r.is_valid is False
        assert "quoted_text_mismatch" in r.error_codes

        # 8. Incorrect source hash.
        bad_hash = valid_cit.model_copy(update={"document_content_hash": "0" * 64})
        r = validate_citation(session, viewer_ctx, bad_hash, answer)
        assert r.is_valid is False
        assert "source_hash_mismatch" in r.error_codes

        # 9. Unauthorized citation (Viewer attempting to cite restricted DOC-005).
        doc5 = session.scalar(select(Document).where(Document.document_id == "DOC-005"))
        assert doc5 is not None
        doc5_quote = "Restricted compliance investigation files must only be accessed by authorized Compliance Officers who have a documented assignment to the active investigation case."
        d5_start = doc5.raw_content.index(doc5_quote)
        doc5_cit = CitationItem(
            document_id="DOC-005",
            document_title=doc5.title,
            section_ref="DOC-005:1.1",
            start_offset=d5_start,
            end_offset=d5_start + len(doc5_quote),
            quoted_text=doc5_quote,
            document_content_hash=doc5.content_hash,
        )
        doc5_ans = f"Investigation files rule: {doc5_quote}"
        r_unauth = validate_citation(session, viewer_ctx, doc5_cit, doc5_ans)
        assert r_unauth.is_valid is False
        assert "unauthorized_document" in r_unauth.error_codes
        assert validate_citation(session, officer_ctx, doc5_cit, doc5_ans).is_valid is True

        # 10. Exact valid quote that does NOT support the answer claim.
        unrelated_answer = (
            "The financial penalty for late tax filings is fifty thousand dollars."
        )
        r_unsupp = validate_citation(session, viewer_ctx, valid_cit, unrelated_answer)
        assert r_unsupp.source_integrity_valid is True
        assert r_unsupp.supports_answer_valid is False
        assert r_unsupp.is_valid is False
        assert "citation_does_not_support_answer" in r_unsupp.error_codes

        # Batch validation raises CitationValidationError & records audit event.
        payload = GeneratedAnswerPayload(
            status="answered",
            answer=unrelated_answer,
            citations=[valid_cit],
            confidence=ConfidenceLevel.HIGH,
        )
        with pytest.raises(CitationValidationError):
            validate_all_citations(session, viewer_ctx, payload)
        evt = session.scalar(
            select(AuditLog).where(AuditLog.action == "CITATION_VALIDATION_FAILED")
        )
        assert evt is not None


def test_malformed_generator_outputs_and_question_request_rejected() -> None:
    # Missing answer
    with pytest.raises(AnswerGenerationError):
        validate_generator_output({"status": "answered", "citations": [], "confidence": "high"})
    # Missing status
    with pytest.raises(AnswerGenerationError):
        validate_generator_output({"answer": "Something.", "citations": [], "confidence": "high"})
    # Invalid confidence
    with pytest.raises(AnswerGenerationError):
        validate_generator_output(
            {"status": "insufficient_evidence", "answer": "None.", "citations": [], "confidence": "certain"}
        )
    # answered with empty citations
    with pytest.raises(AnswerGenerationError):
        validate_generator_output(
            {"status": "answered", "answer": "Claim without citation.", "citations": [], "confidence": "high"}
        )
    # insufficient_evidence with citations
    with pytest.raises(AnswerGenerationError):
        validate_generator_output(
            {
                "status": "insufficient_evidence",
                "answer": "Not enough info.",
                "citations": [
                    {
                        "document_id": "DOC-001",
                        "document_title": "T",
                        "section_ref": "DOC-001:1.1",
                        "start_offset": 0,
                        "end_offset": 5,
                        "quoted_text": "hello",
                        "document_content_hash": "a" * 64,
                    }
                ],
                "confidence": "low",
            }
        )
    # Unexpected extra field on QuestionRequest (role override rejected)
    with pytest.raises(ValidationError):
        QuestionRequest.model_validate(
            {"question": "What is the reporting deadline?", "role": "compliance_officer"}
        )
