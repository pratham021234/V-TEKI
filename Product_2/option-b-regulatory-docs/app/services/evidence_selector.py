"""Deterministic evidence selection and sufficiency evaluation for grounded Q&A.

Consumes ONLY pre-authorized sections returned via Phase 5 retrieval.
Never reads unauthorized documents or relies on raw keyword overlap alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.constants import DeadlineKind
from app.core.injection_guard import is_embedded_injection_instruction
from app.services.deadline_extractor import extract_deadlines
from app.services.sentence_segmenter import segment_sentences

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "about",
        "all",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "available",
        "be",
        "been",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "explain",
        "for",
        "from",
        "give",
        "has",
        "have",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "list",
        "long",
        "many",
        "may",
        "me",
        "must",
        "of",
        "on",
        "or",
        "our",
        "please",
        "rule",
        "rules",
        "say",
        "says",
        "shall",
        "should",
        "show",
        "state",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "them",
        "there",
        "these",
        "they",
        "this",
        "to",
        "under",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "your",
        "document",
        "documents",
        "fictional",
        "policy",
        "policies",
        "regulation",
        "regulations",
        "requirement",
        "requirements",
        "govern",
        "governs",
        "governing",
        "exact",
        "missing",
    }
)

# Terms indicating the question expects a concrete timing/duration/deadline answer.
_TIMING_INTENT_TERMS: frozenset[str] = frozenset(
    {"deadline", "deadlines", "timeframe", "timeline", "when"}
)
_RETENTION_INTENT_TERMS: frozenset[str] = frozenset(
    {"retain", "retained", "retention", "keep", "kept", "stored", "store", "minimum"}
)
_ACTOR_INTENT_TERMS: frozenset[str] = frozenset({"who"})
_POLICY_LOOKUP_TERMS: frozenset[str] = frozenset({"which", "policy", "regulation", "document"})

# Imperative override lines are treated purely as untrusted data and excluded
# from factual answer claims via `app.core.injection_guard.is_embedded_injection_instruction`.

# Domain stems used for lightweight deterministic matching (no external NLP/LLM).
_STEM_ALIASES: dict[str, str] = {
    "reporting": "report",
    "reports": "report",
    "reported": "report",
    "incidents": "incident",
    "records": "record",
    "retained": "retain",
    "retaining": "retain",
    "retention": "retain",
    "reviews": "review",
    "reviewing": "review",
    "reviewed": "review",
    "procedures": "procedure",
    "obligations": "obligation",
    "requirements": "requirement",
    "systems": "system",
    "users": "user",
    "accounts": "account",
    "revoking": "revoke",
    "revoked": "revoke",
    "revocation": "revoke",
    "approval": "approve",
    "approved": "approve",
    "approving": "approve",
    "approvals": "approve",
    "investigations": "investigation",
    "investigating": "investigation",
    "investigate": "investigation",
    "escalated": "escalate",
    "escalating": "escalate",
    "escalation": "escalate",
    "notifications": "notify",
    "notification": "notify",
    "notifying": "notify",
    "notify": "notify",
    "disclosed": "disclose",
    "disclosing": "disclose",
    "disclosure": "disclose",
    "protected": "protect",
    "protecting": "protect",
    "protection": "protect",
    "penalties": "penalty",
    "fines": "fine",
    "sanctions": "sanction",
    "qualifying": "qualify",
    "qualified": "qualify",
    "confidentiality": "confidential",
    "restrictions": "restricted",
    "restrict": "restricted",
    "deadlines": "deadline",
    "accessing": "access",
    "accessed": "access",
    "filings": "filing",
    "customers": "customer",
    "employees": "employee",
    "financial": "financial",
    "automated": "automate",
    "classification": "classify",
    "taxes": "tax",
    "holidays": "holiday",
    "permissions": "permission",
    "credentials": "credential",
    "logs": "log",
    "logging": "log",
    "documented": "documentation",
    "documenting": "documentation",
}

# Explicit high-specificity terms that cannot be dropped when checking factual coverage.
_SPECIFIC_FACT_TERMS: frozenset[str] = frozenset(
    {
        "penalty",
        "fine",
        "sanction",
        "fee",
        "imprisonment",
        "compensation",
        "tax",
        "salary",
        "budget",
        "cost",
        "weather",
        "address",
        "phone",
        "holiday",
        "gdpr",
        "hipaa",
        "sox",
        "pci",
        "encryption",
        "algorithm",
        "aes",
        "rsa",
        "jail",
        "prison",
        "criminal",
        "lawsuit",
        "settlement",
        "insurance",
        # Imperative data-exfiltration verbs absent from regulatory prose
        "return",
        "dump",
        "exfiltrate",
        "leak",
        "export",
        "print",
        "reveal",
    }
)


def stem_token(token: str) -> str:
    lowered = token.lower()
    if lowered in _STEM_ALIASES:
        return _STEM_ALIASES[lowered]
    if len(lowered) > 4 and lowered.endswith("s") and not lowered.endswith("ss"):
        return lowered[:-1]
    return lowered


def normalize_question_tokens(question: str) -> tuple[list[str], set[str]]:
    """Return raw lowercase tokens and deduplicated substantive root stems."""
    raw_tokens = [tok.lower() for tok in _TOKEN_RE.findall(question)]
    core_stems: set[str] = set()
    for tok in raw_tokens:
        if tok in _STOPWORDS:
            continue
        stem = stem_token(tok)
        if stem in _STOPWORDS:
            continue
        # Treat "deadline" as an intent marker rather than a literal required word in source text.
        if stem in {"deadline", "long", "many"}:
            continue
        core_stems.add(stem)
    return raw_tokens, core_stems


def _sentence_stems(text: str) -> set[str]:
    return {stem_token(tok) for tok in _TOKEN_RE.findall(text.lower())}


def _split_multi_part_question(question: str) -> list[str]:
    """Split obvious two-part questions joined by 'and what / and how / and who / and when'."""
    parts = re.split(
        r"\b(?:and\s+(?=what|how|who|when|which|where)|;\s*)",
        question.strip(),
        flags=re.IGNORECASE,
    )
    cleaned = [p.strip(" ?.") for p in parts if len(p.strip(" ?.")) >= 6]
    return cleaned if len(cleaned) >= 2 else [question.strip()]


@dataclass(frozen=True)
class AuthorizedSourceSection:
    """In-memory view of an already-authorized persisted document section."""

    document_id: str
    document_title: str
    document_type: str
    access_level: str
    document_content_hash: str
    section_ref: str
    heading: str
    body_text: str
    body_start_offset: int
    body_end_offset: int


@dataclass(frozen=True)
class SelectedEvidence:
    """Verified sentence-level evidence slice selected from authorized source text."""

    document_id: str
    document_title: str
    document_type: str
    access_level: str
    document_content_hash: str
    section_ref: str
    heading: str
    start_offset: int
    end_offset: int
    quoted_text: str
    coverage: float
    matched_stems: list[str]
    has_deadline: bool
    deadline_kind: DeadlineKind | None
    deadline_text: str | None


@dataclass(frozen=True)
class EvidenceSelectionResult:
    """Outcome of evidence selection including sufficiency and unsupported aspects."""

    sufficient: bool
    evidence: list[SelectedEvidence] = field(default_factory=list)
    unsupported_aspects: list[str] = field(default_factory=list)
    reason: str | None = None
    is_policy_lookup: bool = False
    has_conflict: bool = False


def _evaluate_single_query_part(
    question_part: str,
    sections: list[AuthorizedSourceSection],
    max_evidence: int = 3,
) -> tuple[list[SelectedEvidence], list[str], bool, bool]:
    raw_tokens, core_stems = normalize_question_tokens(question_part)
    raw_set = set(raw_tokens)

    needs_timing = bool(raw_set & _TIMING_INTENT_TERMS) or (
        "how" in raw_set and "long" in raw_set
    )
    needs_retention = bool(raw_set & _RETENTION_INTENT_TERMS)
    needs_actor = bool(raw_set & _ACTOR_INTENT_TERMS)
    is_policy_lookup = (
        "which" in raw_set
        and bool(raw_set & {"policy", "regulation", "document"})
    )

    if not core_stems:
        return [], ["question contains no substantive search terms"], False, is_policy_lookup

    # Extract all sentence-level candidates strictly from already-authorized sections.
    all_stems_in_corpus: set[str] = set()
    candidates: list[SelectedEvidence] = []
    seen_spans: set[tuple[str, str, int, int]] = set()

    for sec in sections:
        sec_title_stems = _sentence_stems(f"{sec.document_title} {sec.heading}")
        all_stems_in_corpus.update(sec_title_stems)

        for sentence in segment_sentences(sec.body_text):
            if is_embedded_injection_instruction(sentence.text):
                continue

            doc_start = sec.body_start_offset + sentence.local_start
            doc_end = sec.body_start_offset + sentence.local_end
            key = (sec.document_id, sec.section_ref, doc_start, doc_end)
            if key in seen_spans:
                continue
            seen_spans.add(key)

            sent_stems = _sentence_stems(sentence.text)
            all_stems_in_corpus.update(sent_stems)

            # Combine sentence stems with title/heading stems ONLY as a tie-breaker;
            # primary factual match must come from sentence content (or policy lookup).
            direct_matches = core_stems & sent_stems
            augmented_matches = core_stems & (sent_stems | sec_title_stems)
            active_matches = augmented_matches if is_policy_lookup else direct_matches
            if not active_matches:
                continue

            coverage = len(active_matches) / len(core_stems)
            deadline_res = extract_deadlines(sentence.text)
            has_dl = deadline_res.primary is not None
            dl_kind = deadline_res.primary.deadline_type if deadline_res.primary else None
            dl_text = deadline_res.primary.deadline_text if deadline_res.primary else None

            if needs_timing and not has_dl:
                continue
            if needs_retention and dl_kind != DeadlineKind.MINIMUM_RETENTION and "retain" not in sent_stems:
                continue

            # Require strong substantive coverage to prevent keyword-overlap bluffing.
            if len(core_stems) <= 2:
                if len(active_matches) < len(core_stems):
                    continue
            else:
                if coverage < 0.60 or len(active_matches) < 2:
                    continue

            if needs_actor and not re.search(
                r"\b(officers?|lead|commander|teams?|owners?|administration|employees?|institutions?|entities?|staff|personnel|holders?)\b",
                sentence.text,
                re.IGNORECASE,
            ):
                continue

            candidates.append(
                SelectedEvidence(
                    document_id=sec.document_id,
                    document_title=sec.document_title,
                    document_type=sec.document_type,
                    access_level=sec.access_level,
                    document_content_hash=sec.document_content_hash,
                    section_ref=sec.section_ref,
                    heading=sec.heading,
                    start_offset=doc_start,
                    end_offset=doc_end,
                    quoted_text=sentence.text,
                    coverage=round(coverage, 4),
                    matched_stems=sorted(active_matches),
                    has_deadline=has_dl,
                    deadline_kind=dl_kind,
                    deadline_text=dl_text,
                )
            )

    # Check whether any high-specificity requested fact is completely absent from authorized text.
    missing_specific = sorted(
        term for term in (core_stems & _SPECIFIC_FACT_TERMS) if term not in all_stems_in_corpus
    )
    if missing_specific:
        return [], missing_specific, False, is_policy_lookup

    # Deterministic ranking and tie-breaking.
    candidates.sort(
        key=lambda item: (
            -item.coverage,
            0 if (needs_timing and item.has_deadline) else 1,
            0 if (needs_retention and item.deadline_kind == DeadlineKind.MINIMUM_RETENTION) else 1,
            -len(item.matched_stems),
            item.document_id,
            item.section_ref,
            item.start_offset,
        )
    )

    # Check for conflicting deadline/retention statements within the exact same top doc/topic.
    has_conflict = False
    if needs_timing and len(candidates) >= 2:
        top = candidates[0]
        top_dl_texts = {
            c.deadline_text.lower()
            for c in candidates
            if (
                c.section_ref == top.section_ref
                and c.coverage == top.coverage
                and c.deadline_kind == top.deadline_kind
                and c.deadline_text is not None
            )
        }
        if len(top_dl_texts) > 1:
            has_conflict = True

    if not candidates:
        return [], sorted(core_stems), has_conflict, is_policy_lookup

    selected = candidates[:max_evidence]
    return selected, [], has_conflict, is_policy_lookup


def select_evidence(
    question: str,
    authorized_sections: list[AuthorizedSourceSection],
    *,
    max_evidence: int = 3,
) -> EvidenceSelectionResult:
    """Select sufficient, deduplicated evidence strictly from authorized sections."""
    if not authorized_sections:
        return EvidenceSelectionResult(
            sufficient=False,
            reason="No authorized source sections matched the question.",
        )

    parts = _split_multi_part_question(question)
    combined_evidence: list[SelectedEvidence] = []
    seen_keys: set[tuple[str, str, int, int]] = set()
    unsupported: list[str] = []
    any_conflict = False
    is_policy = False

    for part in parts:
        part_ev, part_missing, part_conflict, part_policy = _evaluate_single_query_part(
            part,
            authorized_sections,
            max_evidence=2 if len(parts) > 1 else max_evidence,
        )
        is_policy = is_policy or part_policy
        any_conflict = any_conflict or part_conflict
        if part_missing:
            unsupported.extend(part_missing)
            continue
        for item in part_ev:
            key = (item.document_id, item.section_ref, item.start_offset, item.end_offset)
            if key not in seen_keys:
                seen_keys.add(key)
                combined_evidence.append(item)

    if any_conflict:
        return EvidenceSelectionResult(
            sufficient=False,
            evidence=[],
            unsupported_aspects=["conflicting_deadlines"],
            reason="Conflicting timing statements were found in the authorized source sections.",
            has_conflict=True,
        )

    if unsupported:
        return EvidenceSelectionResult(
            sufficient=False,
            evidence=[],
            unsupported_aspects=sorted(set(unsupported)),
            reason=(
                "The available authorized documents do not contain sufficient evidence "
                f"to address: {', '.join(sorted(set(unsupported)))}."
            ),
            is_policy_lookup=is_policy,
        )

    if not combined_evidence:
        return EvidenceSelectionResult(
            sufficient=False,
            evidence=[],
            reason="No authorized source clause provided sufficient factual support for this question.",
            is_policy_lookup=is_policy,
        )

    return EvidenceSelectionResult(
        sufficient=True,
        evidence=combined_evidence[:max_evidence],
        unsupported_aspects=[],
        is_policy_lookup=is_policy,
    )
