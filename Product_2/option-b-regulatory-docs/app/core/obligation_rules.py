"""Deterministic normative-language classification and confidence-scoring rules.

IMPORTANT:
Confidence scores produced here are internal rule-based extraction heuristics
for triaging human review. They are NOT statistical probabilities of legal
correctness or regulatory compliance.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.constants import (
    MEDIUM_CONFIDENCE_THRESHOLD,
    ConfidenceLevel,
    DeadlineKind,
    ObligationType,
)
from app.schemas.obligation import confidence_band
from app.services.deadline_extractor import DeadlineExtractionResult

# Strip quoted substrings strictly for *classification probing* so quoted examples
# like `The term "must" indicates a requirement.` are never mistaken for live duties.
# Original `wording` and offsets are NEVER modified.
_QUOTED_DOUBLE_PATTERN = re.compile(r'"[^"]*"|“[^”]*”')
_QUOTED_SINGLE_PATTERN = re.compile(r"(?<![A-Za-z])'[^']*'(?![A-Za-z])")

_META_EXAMPLE_PATTERN = re.compile(
    r"\b("
    r"for\s+example"
    r"|e\.g\."
    r"|such\s+as\s+['\"]"
    r"|the\s+(?:word|term|phrase|expression)\s+['\"]?(?:must|shall|should|may)\b"
    r"|sample\s+(?:clause|sentence|text|rule)"
    r"|illustrative\s+(?:clause|example|only)"
    r"|indicates?\s+a\s+(?:mandatory|recommended|prohibition|permission)"
    r")\b",
    re.IGNORECASE,
)

_PROHIBITION_PATTERN = re.compile(
    r"\b(?P<marker>must\s+not|shall\s+not|must\s+never|shall\s+never|may\s+not)\b",
    re.IGNORECASE,
)
_REQUIREMENT_PATTERN = re.compile(
    r"\b(?P<marker>must\s+only|must|shall)\b",
    re.IGNORECASE,
)
_GUIDANCE_PATTERN = re.compile(
    r"\b(?P<marker>should\s+not|should|(?:are|is)\s+encouraged\s+to|encouraged\s+to|recommended\s+that|it\s+is\s+recommended)\b",
    re.IGNORECASE,
)
_PERMISSION_PATTERN = re.compile(
    r"\b(?P<marker>may)\b",
    re.IGNORECASE,
)
_UNCERTAIN_PATTERN = re.compile(
    r"\b(?P<marker>(?:are|is)\s+expected\s+to|expected\s+to|intended\s+to|generally\s+required\s+to|ought\s+to)\b",
    re.IGNORECASE,
)

# Phrases declaring that a clause states a recommendation rather than a binding obligation.
_EXPLICIT_NON_MANDATORY_FRAMING = re.compile(
    r"\b(?:recommended\s+practice\s+rather\s+than\s+a\s+mandatory\s+rule"
    r"|non-binding\s+guidance"
    r"|for\s+guidance\s+only"
    r"|optional\s+practice)\b",
    re.IGNORECASE,
)

# Epistemic / descriptive uses of "may" (possibility rather than normative permission).
_NON_NORMATIVE_MAY_PATTERN = re.compile(
    r"\bmay\s+(?:"
    r"be\s+(?:damaged|lost|delayed|affected|impacted|incomplete|unavailable|rejected|subject|required|necessary|changed|updated|revised|insufficient|exposed|compromised|misinterpreted)"
    r"|result\s+in"
    r"|lead\s+to"
    r"|occur"
    r"|arise"
    r"|vary"
    r"|differ"
    r"|depend"
    r"|increase"
    r"|decrease"
    r"|indicate"
    r"|reflect"
    r"|take\s+(?:up\s+to|several|multiple|\d+)"
    r"|have\s+(?:already|not|a|an|different|limited|varying)"
    r"|not\s+always"
    r"|contain"
    r"|fail"
    r")\b",
    re.IGNORECASE,
)

# Non-normative cross-references to requirements described elsewhere.
_REFERENCE_ONLY_PATTERN = re.compile(
    r"\b(?:"
    r"refers?\s+to\s+(?:the\s+|a\s+)?(?:requirement|obligation|policy|regulation|rule)"
    r"|describes?\s+the\s+(?:requirement|obligation|timeline|deadline|procedure)"
    r"|summarizes?\s+the\s+(?:requirement|obligation)"
    r"|in\s+accordance\s+with\s+section\s+\d+"
    r"|see\s+section\s+\d+"
    r")\b",
    re.IGNORECASE,
)

_CONDITIONAL_EXCEPTION_PATTERN = re.compile(
    r"\b(?:except|unless|without\s+a\s+valid|provided\s+(?:that|human)|where\s+applicable|however|notwithstanding|only\s+if)\b",
    re.IGNORECASE,
)

_VAGUE_SUBJECT_PATTERN = re.compile(
    r"^(?:it|this|that|they|these|those|such\s+items|relevant\s+parties|someone|anyone)\b",
    re.IGNORECASE,
)

_NEGATION_COMPLEXITY_PATTERN = re.compile(
    r"\b(?:never|neither|nor|no\s+party|without\s+.*\b(?:or|nor)\b|not\s+.*\bunauthorized\b)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ClassificationDecision:
    """Result of applying deterministic normative classification and confidence rules."""

    obligation_type: ObligationType
    normative_marker: str | None
    confidence: float
    confidence_level: ConfidenceLevel
    in_mandatory_register: bool
    review_required: bool
    uncertainty_reason: str | None
    normalized_summary: str


def _strip_quoted_text_for_analysis(sentence: str) -> str:
    """Remove quoted spans strictly for rule matching (never mutates original wording)."""
    masked = _QUOTED_DOUBLE_PATTERN.sub(" ", sentence)
    masked = _QUOTED_SINGLE_PATTERN.sub(" ", masked)
    return masked


def _has_normative_may(analysis_text: str) -> bool:
    """Return True if ``may`` appears in a permission context rather than epistemic possibility."""
    if not _PERMISSION_PATTERN.search(analysis_text):
        return False
    # Check each occurrence of "may" individually so a mixed sentence can still be detected.
    for match in _PERMISSION_PATTERN.finditer(analysis_text):
        # Ignore "may not" here (handled as prohibition earlier).
        tail = analysis_text[match.start() :]
        if re.match(r"^may\s+not\b", tail, re.IGNORECASE):
            continue
        if re.match(r"^may\s+[A-Za-z]+", tail, re.IGNORECASE) and _NON_NORMATIVE_MAY_PATTERN.match(tail):
            continue
        return True
    return False


def _build_normalized_summary(
    obligation_type: ObligationType,
    sentence: str,
    deadline: DeadlineExtractionResult,
) -> str:
    """Build a concise deterministic human-readable summary without altering source wording."""
    prefix_map = {
        ObligationType.REQUIREMENT: "Requirement",
        ObligationType.PROHIBITION: "Prohibition",
        ObligationType.PERMISSION: "Permission",
        ObligationType.GUIDANCE: "Guidance",
        ObligationType.UNCERTAIN: "Review required",
    }
    compact = re.sub(r"\s+", " ", sentence).strip().rstrip(".")
    if len(compact) > 150:
        compact = compact[:147].rstrip() + "..."
    summary = f"{prefix_map[obligation_type]}: {compact}."
    if deadline.primary is not None:
        summary = f"{summary} [{deadline.primary.deadline_type.value}: {deadline.primary.deadline_text}]"
    return summary


def _finalize_score(
    base: float,
    analysis_text: str,
    deadline: DeadlineExtractionResult,
    *,
    mixed_markers: bool = False,
) -> tuple[float, list[str]]:
    """Apply transparent deterministic confidence deductions and return adjustment notes."""
    score = base
    reasons: list[str] = []

    if mixed_markers:
        score -= 0.10
        reasons.append("mixed normative markers in the same sentence")

    if _CONDITIONAL_EXCEPTION_PATTERN.search(analysis_text):
        score -= 0.08
        reasons.append("conditional or exception clause present")

    if _NEGATION_COMPLEXITY_PATTERN.search(analysis_text):
        score -= 0.04
        reasons.append("compound negation wording")

    if _VAGUE_SUBJECT_PATTERN.search(analysis_text.strip()):
        score -= 0.12
        reasons.append("uncertain or pronoun subject")

    if len(analysis_text) > 220:
        score -= 0.04
        reasons.append("long compound sentence (>220 characters)")

    if deadline.has_ambiguous_timing:
        score -= 0.15
        reasons.append("ambiguous or unnormalizable timing expression")

    if deadline.has_unqualified_days:
        score -= 0.05
        reasons.append("unqualified 'days' unit (business vs calendar unspecified)")

    if deadline.total_matches > 1:
        score -= 0.05
        reasons.append("multiple timing expressions in one sentence")

    score = round(max(0.0, min(1.0, score)), 2)
    return score, reasons


def classify_sentence(
    sentence: str,
    deadline: DeadlineExtractionResult,
) -> ClassificationDecision | None:
    """Classify a single sentence using deterministic normative rules.

    Returns ``None`` for non-normative descriptive text, quoted meta-examples,
    cross-reference-only sentences, and adversarial imperative lines that lack
    authoritative normative markers.
    """
    if not sentence or not sentence.strip():
        return None

    # Never classify meta-examples / definitions talking ABOUT normative keywords.
    if _META_EXAMPLE_PATTERN.search(sentence):
        return None

    analysis_text = _strip_quoted_text_for_analysis(sentence)
    if not analysis_text.strip():
        return None

    # Check live normative markers outside quotes (prohibition checked before requirement).
    prohibition_match = _PROHIBITION_PATTERN.search(analysis_text)
    requirement_match = _REQUIREMENT_PATTERN.search(analysis_text)
    guidance_match = _GUIDANCE_PATTERN.search(analysis_text)
    uncertain_match = _UNCERTAIN_PATTERN.search(analysis_text)
    has_permission = _has_normative_may(analysis_text)
    has_non_mandatory_framing = bool(_EXPLICIT_NON_MANDATORY_FRAMING.search(analysis_text))

    # Avoid falsely classifying bare cross-references when no strong normative verb applies.
    if _REFERENCE_ONLY_PATTERN.search(analysis_text) and not (
        prohibition_match or requirement_match or guidance_match or uncertain_match
    ):
        return None

    # Strip out prohibition spans when checking whether a separate live requirement also exists.
    req_without_prohibition = None
    if requirement_match is not None:
        cleaned_for_req = _PROHIBITION_PATTERN.sub(" ", analysis_text)
        req_without_prohibition = _REQUIREMENT_PATTERN.search(cleaned_for_req)

    has_prohibition = prohibition_match is not None
    has_requirement = req_without_prohibition is not None
    has_guidance = guidance_match is not None
    has_uncertain = uncertain_match is not None

    if not (has_prohibition or has_requirement or has_guidance or has_permission or has_uncertain):
        return None

    # Decide primary classification and base confidence.
    obligation_type: ObligationType
    marker: str
    base_score: float
    mixed = False
    forced_review_reasons: list[str] = []

    if has_non_mandatory_framing and has_guidance and not has_prohibition and not has_requirement:
        # Explicit guidance framing (e.g. DOC-004:1.4 sentence 2 mixing "should" and "may").
        obligation_type = ObligationType.GUIDANCE
        marker = guidance_match.group("marker").lower()
        base_score = 0.90
        if has_permission:
            mixed = True
            forced_review_reasons.append(
                "Sentence mixes guidance ('should') and permission ('may') markers."
            )
    elif (has_prohibition or has_requirement) and (has_guidance or has_permission or has_uncertain):
        # Mixed binding + non-binding wording in one sentence is inherently ambiguous.
        obligation_type = ObligationType.UNCERTAIN
        first_marker = (
            prohibition_match.group("marker")
            if prohibition_match
            else req_without_prohibition.group("marker")
        )
        marker = first_marker.lower()
        base_score = 0.62
        mixed = True
        forced_review_reasons.append(
            "Sentence combines mandatory and non-mandatory/uncertain normative expressions."
        )
    elif has_prohibition:
        obligation_type = ObligationType.PROHIBITION
        marker = prohibition_match.group("marker").lower()
        # Slightly lower confidence for "may not" than "must not" / "shall not".
        base_score = 0.91 if marker == "may not" else 0.95
        if has_requirement:
            mixed = True
            forced_review_reasons.append(
                "Sentence contains both a prohibition and a separate positive requirement."
            )
    elif has_requirement:
        obligation_type = ObligationType.REQUIREMENT
        marker = req_without_prohibition.group("marker").lower()
        base_score = 0.94 if marker in {"must", "must only"} else 0.93
    elif has_uncertain:
        obligation_type = ObligationType.UNCERTAIN
        marker = uncertain_match.group("marker").lower()
        base_score = 0.58
        forced_review_reasons.append(
            f"Expression '{marker}' is ambiguous and requires human classification review."
        )
    elif has_guidance:
        obligation_type = ObligationType.GUIDANCE
        marker = guidance_match.group("marker").lower()
        base_score = 0.92 if marker in {"should", "should not"} else 0.89
        if has_permission:
            mixed = True
            forced_review_reasons.append(
                "Sentence mixes guidance and permission markers."
            )
    else:
        obligation_type = ObligationType.PERMISSION
        marker = "may"
        base_score = 0.90

    score, deductions = _finalize_score(
        base_score,
        analysis_text,
        deadline,
        mixed_markers=mixed,
    )
    band = confidence_band(score)

    review_reasons = list(forced_review_reasons)
    if deadline.has_ambiguous_timing:
        if deadline.primary is not None and deadline.primary.note:
            review_reasons.append(deadline.primary.note)
        else:
            review_reasons.append("Sentence contains an ambiguous timing expression.")
    if deadline.has_unqualified_days:
        review_reasons.append(
            "Timing expression uses unqualified 'days'; specify business or calendar days."
        )
    if score < MEDIUM_CONFIDENCE_THRESHOLD and not review_reasons:
        review_reasons.append(
            f"Extraction confidence ({score:.2f}) is below the {MEDIUM_CONFIDENCE_THRESHOLD:.2f} threshold."
        )
    if obligation_type == ObligationType.UNCERTAIN and not review_reasons:
        review_reasons.append("Normative classification is uncertain and requires review.")

    # Surface medium-confidence ambiguity reasons whenever review is triggered.
    review_required = (
        score < MEDIUM_CONFIDENCE_THRESHOLD
        or obligation_type == ObligationType.UNCERTAIN
        or deadline.has_ambiguous_timing
        or deadline.has_unqualified_days
        or mixed
    )
    if review_required and deductions:
        note = "Confidence adjusted for: " + "; ".join(deductions) + "."
        if note not in review_reasons:
            review_reasons.append(note)

    in_mandatory_register = (
        obligation_type in {ObligationType.REQUIREMENT, ObligationType.PROHIBITION}
        and score >= MEDIUM_CONFIDENCE_THRESHOLD
    )

    uncertainty_reason = " ".join(review_reasons) if review_required else None
    summary = _build_normalized_summary(obligation_type, sentence, deadline)

    return ClassificationDecision(
        obligation_type=obligation_type,
        normative_marker=marker,
        confidence=score,
        confidence_level=band,
        in_mandatory_register=in_mandatory_register,
        review_required=review_required,
        uncertainty_reason=uncertainty_reason,
        normalized_summary=summary,
    )
