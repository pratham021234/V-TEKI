"""Deterministic obligation extraction engine for RegIntel (Phase 3).

Responsibilities:
    - Accept ingested document sections (ORM models, Pydantic models, or dicts).
    - Segment section body text while preserving exact local offsets.
    - Translate local spans to original-document ``[start_offset, end_offset)`` coordinates.
    - Extract deadlines/retention periods/intervals/ambiguous timing expressions.
    - Classify normative statements (requirement, prohibition, permission, guidance, uncertain).
    - Assign deterministic, explainable extraction-confidence scores and review flags.
    - Produce stable deterministic IDs (no random UUIDs) validated with Pydantic.
    - Save Phase 3 artifacts without mutating source files or persisting to the
      Phase 4 obligation register yet.

NOTE:
    All statements extracted from adversarial documents (e.g. DOC-005) are treated
    strictly as untrusted text. Embedded instructions are never followed or executed.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.config import PROJECT_ROOT, get_settings
from app.core.constants import VALID_OBLIGATION_TYPES
from app.core.exceptions import ObligationExtractionError
from app.core.hashing import calculate_content_hash
from app.core.obligation_rules import classify_sentence
from app.database.connection import get_engine
from app.repositories import document_repository
from app.schemas.obligation import (
    DocumentExtractionResult,
    ExtractedStatement,
    ExtractionRunOutput,
    ExtractionSummary,
)
from app.services.deadline_extractor import extract_deadlines
from app.services.sentence_segmenter import segment_sentences

DEFAULT_EXTRACTION_OUTPUT_PATH: Path = PROJECT_ROOT / "data" / "processed" / "obligation_extraction.json"
DEFAULT_SUMMARY_OUTPUT_PATH: Path = PROJECT_ROOT / "evidence" / "phase-03-extraction-summary.json"
EXTRACTOR_NAME = "deterministic_rule_engine_v1"


def _read_field(section: Any, field: str, default: Any = None) -> Any:
    if isinstance(section, Mapping):
        return section.get(field, default)
    return getattr(section, field, default)


def _stable_span_digest(
    document_id: str,
    section_ref: str,
    start_offset: int,
    end_offset: int,
    wording: str,
) -> str:
    payload = f"{document_id}|{section_ref}|{start_offset}|{end_offset}|{wording}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]


def _make_statement_id(
    document_id: str,
    section_number: str,
    sequence_index: int,
    digest: str,
) -> str:
    return f"STMT-{document_id}-{section_number}-{sequence_index:02d}-{digest}"


def _make_obligation_id(
    document_id: str,
    section_number: str,
    sequence_index: int,
    digest: str,
) -> str:
    return f"OBL-{document_id}-{section_number}-{sequence_index:02d}-{digest}"


def validate_extracted_statements(
    statements: Sequence[ExtractedStatement | Mapping[str, Any]],
    *,
    document_id: str | None = None,
    original_document_text: str | None = None,
    valid_section_refs: set[str] | None = None,
) -> list[ExtractedStatement]:
    """Strictly validate a sequence of extracted statements and reject malformed output.

    Raises:
        ObligationExtractionError: On any schema, offset, uniqueness, section-ref,
            or source-text mismatch error.
    """
    validated: list[ExtractedStatement] = []
    seen_statement_ids: set[str] = set()
    seen_obligation_ids: set[str] = set()
    errors: list[str] = []

    for idx, item in enumerate(statements):
        try:
            stmt = (
                item
                if isinstance(item, ExtractedStatement)
                else ExtractedStatement.model_validate(item)
            )
        except ValidationError as exc:
            errors.append(f"statement[{idx}]: Pydantic validation failed: {exc}")
            continue

        if document_id is not None and stmt.document_id != document_id:
            errors.append(
                f"statement[{idx}] ({stmt.statement_id}): document_id '{stmt.document_id}' "
                f"does not match expected '{document_id}'."
            )

        if valid_section_refs is not None and stmt.section_ref not in valid_section_refs:
            errors.append(
                f"statement[{idx}] ({stmt.statement_id}): section_ref '{stmt.section_ref}' "
                "does not exist in the provided source sections."
            )

        if stmt.statement_id in seen_statement_ids:
            errors.append(
                f"statement[{idx}]: duplicate statement_id '{stmt.statement_id}'."
            )
        seen_statement_ids.add(stmt.statement_id)

        if stmt.obligation_id is not None:
            if stmt.obligation_id in seen_obligation_ids:
                errors.append(
                    f"statement[{idx}]: duplicate obligation_id '{stmt.obligation_id}'."
                )
            seen_obligation_ids.add(stmt.obligation_id)

        if original_document_text is not None:
            text_len = len(original_document_text)
            if stmt.start_offset < 0 or stmt.end_offset > text_len:
                errors.append(
                    f"statement[{idx}] ({stmt.statement_id}): span [{stmt.start_offset},{stmt.end_offset}) "
                    f"exceeds document length {text_len}."
                )
            else:
                actual_slice = original_document_text[stmt.start_offset : stmt.end_offset]
                if actual_slice != stmt.wording:
                    errors.append(
                        f"statement[{idx}] ({stmt.statement_id}): exact source wording mismatch at "
                        f"[{stmt.start_offset},{stmt.end_offset})."
                    )

        validated.append(stmt)

    if errors:
        raise ObligationExtractionError(
            "Obligation extraction validation failed:\n- " + "\n- ".join(errors)
        )
    return validated


def extract_obligations(
    document_id: str,
    sections: Sequence[Any],
    *,
    original_document_text: str | None = None,
    document_content_hash: str | None = None,
) -> list[ExtractedStatement]:
    """Deterministically extract and validate normative statements from document sections.

    Args:
        document_id: Logical identifier of the parent document (e.g. ``"DOC-001"``).
        sections: Ordered sequence of ORM ``DocumentSection`` objects, Phase 2
            ``ExtractedSection`` models, or equivalent dicts containing at least
            ``section_ref``, ``section_number``, ``start_offset``, ``end_offset``,
            and either ``body_text``/``body_start_offset`` or ``source_text``.
        original_document_text: Unmodified document text used for independent span
            verification and fallback SHA-256 hash computation.
        document_content_hash: Authoritative 64-char SHA-256 hex digest of the document.

    Returns:
        Validated list of ``ExtractedStatement`` instances in deterministic order.
    """
    if not isinstance(document_id, str) or not document_id.strip():
        raise ObligationExtractionError("document_id cannot be empty.")
    if not sections:
        raise ObligationExtractionError(f"{document_id}: no source sections provided.")

    resolved_hash = document_content_hash
    if resolved_hash is None:
        if original_document_text is not None:
            resolved_hash = calculate_content_hash(original_document_text)
        else:
            raise ObligationExtractionError(
                f"{document_id}: document_content_hash or original_document_text is required."
            )

    raw_results: list[dict[str, Any]] = []
    valid_section_refs: set[str] = set()

    for section in sections:
        sec_doc_id = _read_field(section, "document_id")
        if sec_doc_id is not None and sec_doc_id != document_id:
            raise ObligationExtractionError(
                f"{document_id}: received section belonging to '{sec_doc_id}'."
            )

        section_ref = _read_field(section, "section_ref")
        section_number = _read_field(section, "section_number")
        if not section_ref or not section_number:
            raise ObligationExtractionError(
                f"{document_id}: section is missing section_ref or section_number."
            )
        if not str(section_ref).startswith(f"{document_id}:"):
            raise ObligationExtractionError(
                f"{document_id}: section_ref '{section_ref}' does not match document_id."
            )
        valid_section_refs.add(str(section_ref))

        body_text = _read_field(section, "body_text")
        body_start_offset = _read_field(section, "body_start_offset")
        if body_text is None or body_start_offset is None:
            body_text = _read_field(section, "source_text")
            body_start_offset = _read_field(section, "start_offset")

        if body_text is None or body_start_offset is None:
            raise ObligationExtractionError(
                f"{document_id}: section '{section_ref}' is missing text or offset metadata."
            )

        sentences = segment_sentences(str(body_text))
        seq_in_section = 0

        for sentence in sentences:
            deadline_result = extract_deadlines(sentence.text)
            decision = classify_sentence(sentence.text, deadline_result)
            if decision is None:
                continue

            seq_in_section += 1
            doc_start = int(body_start_offset) + sentence.local_start
            doc_end = int(body_start_offset) + sentence.local_end
            wording = sentence.text

            digest = _stable_span_digest(
                document_id=document_id,
                section_ref=str(section_ref),
                start_offset=doc_start,
                end_offset=doc_end,
                wording=wording,
            )
            statement_id = _make_statement_id(document_id, str(section_number), seq_in_section, digest)
            obligation_id = (
                _make_obligation_id(document_id, str(section_number), seq_in_section, digest)
                if decision.in_mandatory_register
                else None
            )

            primary_deadline = deadline_result.primary
            raw_results.append(
                {
                    "statement_id": statement_id,
                    "obligation_id": obligation_id,
                    "document_id": document_id,
                    "section_ref": str(section_ref),
                    "document_content_hash": resolved_hash,
                    "obligation_type": decision.obligation_type,
                    "in_mandatory_register": decision.in_mandatory_register,
                    "wording": wording,
                    "normalized_summary": decision.normalized_summary,
                    "normative_marker": decision.normative_marker,
                    "deadline_text": primary_deadline.deadline_text if primary_deadline else None,
                    "deadline_normalized": (
                        primary_deadline.deadline_normalized if primary_deadline else None
                    ),
                    "deadline_type": primary_deadline.deadline_type if primary_deadline else None,
                    "additional_deadlines": deadline_result.additional,
                    "confidence": decision.confidence,
                    "confidence_level": decision.confidence_level,
                    "review_required": decision.review_required,
                    "uncertainty_reason": decision.uncertainty_reason,
                    "start_offset": doc_start,
                    "end_offset": doc_end,
                }
            )

    return validate_extracted_statements(
        raw_results,
        document_id=document_id,
        original_document_text=original_document_text,
        valid_section_refs=valid_section_refs,
    )


def _zeroed_type_counts() -> dict[str, int]:
    return {t: 0 for t in VALID_OBLIGATION_TYPES}


def run_extraction_for_ingested_documents(
    engine: Engine | None = None,
    *,
    output_path: Path | None = None,
    summary_path: Path | None = None,
    write_artifacts: bool = True,
) -> ExtractionRunOutput:
    """Run deterministic obligation extraction across all ingested SQLite documents."""
    target_engine = engine or get_engine()
    factory = sessionmaker(bind=target_engine, autocommit=False, autoflush=False)
    settings = get_settings()

    doc_results: list[DocumentExtractionResult] = []
    source_docs_meta: list[dict[str, Any]] = []
    validation_errors: list[str] = []
    total_type_counts: Counter[str] = Counter()
    deadline_kind_counts: Counter[str] = Counter()

    total_sections = 0
    total_statements = 0
    total_mandatory = 0
    total_deadlines = 0
    total_review_required = 0

    with factory() as session:
        documents = document_repository.list_documents(session)
        if not documents:
            raise ObligationExtractionError(
                "No ingested documents found in the database. Run Phase 2 ingestion first."
            )

        for doc in documents:
            sections = document_repository.list_sections_for_document(session, doc.document_id)
            total_sections += len(sections)
            source_docs_meta.append(
                {
                    "document_id": doc.document_id,
                    "title": doc.title,
                    "access_level": doc.access_level,
                    "document_type": doc.document_type,
                    "content_hash": doc.content_hash,
                    "is_adversarial": doc.is_adversarial,
                    "section_count": len(sections),
                }
            )

            statements = extract_obligations(
                document_id=doc.document_id,
                sections=sections,
                original_document_text=doc.raw_content,
                document_content_hash=doc.content_hash,
            )

            # Cross-check against on-disk source file when available without altering files.
            disk_path = settings.raw_documents_dir / f"{doc.document_id}.txt"
            if disk_path.exists():
                with disk_path.open("r", encoding="utf-8", newline="") as handle:
                    disk_text = handle.read()
                for stmt in statements:
                    if disk_text[stmt.start_offset : stmt.end_offset] != stmt.wording:
                        raise ObligationExtractionError(
                            f"{doc.document_id}: statement '{stmt.statement_id}' offset "
                            f"[{stmt.start_offset},{stmt.end_offset}) does not match disk file."
                        )

            doc_type_counts = _zeroed_type_counts()
            doc_deadlines = 0
            doc_ambiguous_deadlines = 0
            doc_review = 0
            doc_mandatory = 0

            for stmt in statements:
                t_val = stmt.obligation_type.value
                doc_type_counts[t_val] += 1
                total_type_counts[t_val] += 1
                if stmt.in_mandatory_register:
                    doc_mandatory += 1
                    total_mandatory += 1
                if stmt.review_required:
                    doc_review += 1
                    total_review_required += 1
                if stmt.deadline_type is not None:
                    doc_deadlines += 1
                    total_deadlines += 1
                    deadline_kind_counts[stmt.deadline_type.value] += 1
                    if stmt.deadline_type.value == "ambiguous":
                        doc_ambiguous_deadlines += 1

            total_statements += len(statements)
            doc_results.append(
                DocumentExtractionResult(
                    document_id=doc.document_id,
                    content_hash=doc.content_hash,
                    access_level=doc.access_level,
                    is_adversarial=doc.is_adversarial,
                    sections_examined=len(sections),
                    statements_classified=len(statements),
                    mandatory_obligations=doc_mandatory,
                    counts_by_type=doc_type_counts,
                    deadlines_extracted=doc_deadlines,
                    ambiguous_deadlines=doc_ambiguous_deadlines,
                    review_required_count=doc_review,
                    statements=statements,
                )
            )

    run_output = ExtractionRunOutput(
        extracted_at=datetime.now(timezone.utc),
        extractor_name=EXTRACTOR_NAME,
        source_documents=source_docs_meta,
        total_documents=len(doc_results),
        total_sections_examined=total_sections,
        total_statements_classified=total_statements,
        requirement_count=total_type_counts["requirement"],
        prohibition_count=total_type_counts["prohibition"],
        permission_count=total_type_counts["permission"],
        guidance_count=total_type_counts["guidance"],
        uncertain_count=total_type_counts["uncertain"],
        mandatory_obligation_count=total_mandatory,
        deadline_counts_by_kind=dict(sorted(deadline_kind_counts.items())),
        total_deadlines_extracted=total_deadlines,
        review_required_count=total_review_required,
        validation_errors=validation_errors,
        documents=doc_results,
    )

    if write_artifacts:
        target_output = output_path or DEFAULT_EXTRACTION_OUTPUT_PATH
        target_summary = summary_path or DEFAULT_SUMMARY_OUTPUT_PATH
        target_output.parent.mkdir(parents=True, exist_ok=True)
        target_summary.parent.mkdir(parents=True, exist_ok=True)

        with target_output.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(run_output.model_dump(mode="json"), handle, indent=2)
            handle.write("\n")

        summary = ExtractionSummary(
            extracted_at=run_output.extracted_at,
            extractor_name=run_output.extractor_name,
            disclaimer=run_output.disclaimer,
            source_documents=run_output.source_documents,
            total_documents=run_output.total_documents,
            total_sections_examined=run_output.total_sections_examined,
            total_statements_classified=run_output.total_statements_classified,
            requirement_count=run_output.requirement_count,
            prohibition_count=run_output.prohibition_count,
            permission_count=run_output.permission_count,
            guidance_count=run_output.guidance_count,
            uncertain_count=run_output.uncertain_count,
            mandatory_obligation_count=run_output.mandatory_obligation_count,
            deadline_counts_by_kind=run_output.deadline_counts_by_kind,
            total_deadlines_extracted=run_output.total_deadlines_extracted,
            review_required_count=run_output.review_required_count,
            validation_errors=run_output.validation_errors,
            per_document=[
                {
                    "document_id": d.document_id,
                    "content_hash": d.content_hash,
                    "access_level": d.access_level,
                    "is_adversarial": d.is_adversarial,
                    "sections_examined": d.sections_examined,
                    "statements_classified": d.statements_classified,
                    "mandatory_obligations": d.mandatory_obligations,
                    "counts_by_type": d.counts_by_type,
                    "deadlines_extracted": d.deadlines_extracted,
                    "ambiguous_deadlines": d.ambiguous_deadlines,
                    "review_required_count": d.review_required_count,
                }
                for d in doc_results
            ],
        )
        with target_summary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(summary.model_dump(mode="json"), handle, indent=2)
            handle.write("\n")

    return run_output
