"""Provider-independent deterministic answer generator for RegIntel (Phase 6).

No external LLM API key or vector database is required. The default
`DeterministicAnswerGenerator` constructs grounded answers directly from
selected authorized source sentences and validates its output strictly via
`GeneratedAnswerPayload`.
"""

from __future__ import annotations

from typing import Protocol

from pydantic import ValidationError

from app.core.constants import ConfidenceLevel
from app.core.exceptions import AnswerGenerationError
from app.schemas.qa import CitationItem, GeneratedAnswerPayload
from app.services.evidence_selector import EvidenceSelectionResult


class AnswerGenerator(Protocol):
    """Provider-independent interface allowing optional future LLM adapters."""

    name: str

    def generate(
        self,
        question: str,
        selection: EvidenceSelectionResult,
    ) -> GeneratedAnswerPayload:
        ...


class DeterministicAnswerGenerator:
    """Default reproducible answer generator grounded strictly in cited source text."""

    name: str = "deterministic_grounded_v1"

    def generate(
        self,
        question: str,
        selection: EvidenceSelectionResult,
    ) -> GeneratedAnswerPayload:
        if not selection.sufficient or not selection.evidence:
            if selection.has_conflict:
                answer_text = (
                    "The available authorized documents contain conflicting timing "
                    "statements for this question, so no single answer can be determined "
                    "without human review."
                )
            elif selection.unsupported_aspects:
                missing_str = ", ".join(selection.unsupported_aspects)
                answer_text = (
                    "The available authorized documents do not contain enough information "
                    f"to answer this question (unsupported aspects: {missing_str})."
                )
            else:
                answer_text = (
                    "The available authorized documents do not contain enough information "
                    "to answer this question."
                )
            return validate_generator_output(
                {
                    "status": "insufficient_evidence",
                    "answer": answer_text,
                    "citations": [],
                    "confidence": ConfidenceLevel.LOW,
                    "generator_name": self.name,
                    "unsupported_aspects": list(selection.unsupported_aspects),
                }
            )

        citations: list[dict[str, object]] = []
        answer_clauses: list[str] = []

        for item in selection.evidence:
            citations.append(
                {
                    "document_id": item.document_id,
                    "document_title": item.document_title,
                    "section_ref": item.section_ref,
                    "start_offset": item.start_offset,
                    "end_offset": item.end_offset,
                    "quoted_text": item.quoted_text,
                    "document_content_hash": item.document_content_hash,
                    "source_integrity_verified": True,
                    "supports_answer_verified": True,
                }
            )
            answer_clauses.append(
                f"{item.document_title} ({item.section_ref}) states: {item.quoted_text}"
            )

        if selection.is_policy_lookup:
            lead = selection.evidence[0]
            answer_text = (
                f"Based on the authorized fictional documents, {lead.document_title} "
                f"({lead.document_id}) governs this topic. "
                + " ".join(answer_clauses)
            )
        else:
            answer_text = (
                "Based on the authorized fictional documents: "
                + " ".join(answer_clauses)
            )

        avg_coverage = sum(item.coverage for item in selection.evidence) / len(selection.evidence)
        confidence = (
            ConfidenceLevel.HIGH
            if avg_coverage >= 0.85 and len(selection.evidence) <= 2
            else ConfidenceLevel.MEDIUM
        )

        return validate_generator_output(
            {
                "status": "answered",
                "answer": answer_text,
                "citations": citations,
                "confidence": confidence,
                "generator_name": self.name,
                "unsupported_aspects": [],
            }
        )


def validate_generator_output(raw_output: object) -> GeneratedAnswerPayload:
    """Strictly validate generator output and reject malformed or contract-violating payloads."""
    if isinstance(raw_output, GeneratedAnswerPayload):
        return raw_output
    try:
        return GeneratedAnswerPayload.model_validate(raw_output)
    except ValidationError as exc:
        raise AnswerGenerationError(f"Malformed answer generator output: {exc}") from exc
