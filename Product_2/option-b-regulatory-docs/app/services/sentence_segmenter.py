"""Deterministic sentence segmentation preserving exact local character offsets."""

from __future__ import annotations

from dataclasses import dataclass

_ABBREVIATIONS: frozenset[str] = frozenset(
    {
        "e.g",
        "i.e",
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "sr",
        "jr",
        "no",
        "sec",
        "art",
        "fig",
        "inc",
        "ltd",
        "llc",
        "pt",
        "co",
        "corp",
        "vs",
        "etc",
        "approx",
        "ref",
    }
)


@dataclass(frozen=True)
class SentenceSpan:
    """Exact half-open character span ``[local_start, local_end)`` inside a section body."""

    local_start: int
    local_end: int
    text: str


def _is_abbreviation_dot(text: str, dot_idx: int) -> bool:
    """Return True if the period at ``dot_idx`` appears to terminate a known abbreviation."""
    end = dot_idx
    start = end
    while start > 0 and (text[start - 1].isalpha() or text[start - 1] == "."):
        start -= 1
    token = text[start:end].lower().strip(".")
    if not token:
        return False
    if token in _ABBREVIATIONS:
        return True
    # Single uppercase initial (e.g. "J. Smith").
    if len(token) == 1 and text[start:end].isupper():
        return True
    return False


def _is_decimal_or_section_dot(text: str, dot_idx: int) -> bool:
    """Return True if ``.`` sits inside a numeric token such as ``1.1`` or ``3.5``."""
    return (
        dot_idx > 0
        and dot_idx + 1 < len(text)
        and text[dot_idx - 1].isdigit()
        and text[dot_idx + 1].isdigit()
    )


def _trim_span(text: str, start: int, end: int) -> SentenceSpan | None:
    """Trim surrounding whitespace strictly via index arithmetic (never mutating text)."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if start >= end:
        return None
    return SentenceSpan(local_start=start, local_end=end, text=text[start:end])


def segment_sentences(text: str) -> list[SentenceSpan]:
    """Segment text into exact sentence spans without altering characters or whitespace.

    Guarantees for every returned span ``s``:
        ``text[s.local_start:s.local_end] == s.text``
    """
    if not text or not text.strip():
        return []

    spans: list[SentenceSpan] = []
    n = len(text)
    seg_start = 0
    idx = 0

    while idx < n:
        ch = text[idx]

        # Split blank lines (paragraph boundaries).
        if ch in "\r\n":
            nl_end = idx
            if ch == "\r" and idx + 1 < n and text[idx + 1] == "\n":
                nl_end = idx + 2
            else:
                nl_end = idx + 1

            # Check if previous non-space char ended a sentence/heading (".", "!", "?", ":").
            prev_idx = idx - 1
            while prev_idx >= seg_start and text[prev_idx] in " \t":
                prev_idx -= 1
            prev_ended_clause = prev_idx >= seg_start and text[prev_idx] in ".!?:"

            # Check if this is a blank line (paragraph break).
            peek = nl_end
            while peek < n and text[peek] in " \t":
                peek += 1
            is_paragraph_break = peek < n and text[peek] in "\r\n"

            if prev_ended_clause or is_paragraph_break:
                span = _trim_span(text, seg_start, idx)
                if span is not None:
                    spans.append(span)
                seg_start = nl_end
                idx = nl_end
                continue

            idx = nl_end
            continue

        # Standard sentence-ending punctuation followed by whitespace or EOF.
        if ch in ".!?":
            next_idx = idx + 1
            if ch == ".":
                if _is_decimal_or_section_dot(text, idx):
                    idx += 1
                    continue
                if _is_abbreviation_dot(text, idx):
                    idx += 1
                    continue
                # Skip ellipses ("...").
                if next_idx < n and text[next_idx] == ".":
                    idx += 1
                    continue

            # Include closing quote/bracket attached right after punctuation.
            close_idx = next_idx
            while close_idx < n and text[close_idx] in "\"')]}»”’":
                close_idx += 1

            at_end = close_idx >= n
            followed_by_space = close_idx < n and text[close_idx].isspace()
            if at_end or followed_by_space:
                span = _trim_span(text, seg_start, close_idx)
                if span is not None:
                    spans.append(span)
                seg_start = close_idx
                idx = close_idx
                continue

        idx += 1

    trailing = _trim_span(text, seg_start, n)
    if trailing is not None:
        spans.append(trailing)

    return spans
