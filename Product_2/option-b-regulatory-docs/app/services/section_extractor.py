"""Deterministic section extraction with exact original-source character offsets.

Offset convention:
    All offsets are **zero-based, half-open Python string ranges**
    ``[start_offset, end_offset)`` computed directly against the unmodified,
    decoded UTF-8 source text (read with ``newline=""`` so original line endings
    such as ``\\n`` or ``\\r\\n`` are preserved verbatim).

Invariant:
    For every extracted section ``sec``:
        ``original_text[sec.start_offset:sec.end_offset] == sec.source_text``
        ``original_text[sec.body_start_offset:sec.body_end_offset] == sec.body_text``
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.constants import INTRO_SECTION_NUMBER
from app.core.exceptions import SectionExtractionError
from app.schemas.ingestion import ExtractedSection, OffsetVerificationResult

_LINE_PATTERN = re.compile(r"[^\r\n]*(?:\r\n|\n|\r)|[^\r\n]+")
_HEADER_LINE_PATTERN = re.compile(r"^(?P<key>[A-Z][A-Z0-9 _-]{1,40}):[ \t]*(?P<value>[^\r\n]*)$")
_VALID_SECTION_PATTERN = re.compile(
    r"^[ \t]*SECTION[ \t]+(?P<number>\d+(?:\.\d+)*)"
    r"(?:[ \t]*[-–—:][ \t]*(?P<heading>[^\r\n]*))?[ \t]*$"
)
# Matches all-caps "SECTION..." heading candidates so malformed headings fail loudly
# without flagging normal prose like "Section 1.1 requires...".
_MALFORMED_HEADING_PATTERN = re.compile(r"^[ \t]*SECTION(?:\b|[ \t]*$)")


@dataclass(frozen=True)
class _LineSpan:
    """Exact character coordinates of a single line inside the original text."""

    start: int
    content_end: int  # Excludes trailing line ending characters (\r, \n).
    end: int          # Includes trailing line ending characters.
    content: str


def _split_lines_with_offsets(original_text: str) -> list[_LineSpan]:
    """Split text into lines while preserving exact offsets and line endings."""
    spans: list[_LineSpan] = []
    for match in _LINE_PATTERN.finditer(original_text):
        raw_line = match.group(0)
        start = match.start()
        end = match.end()
        if raw_line.endswith("\r\n"):
            content = raw_line[:-2]
            content_end = end - 2
        elif raw_line.endswith(("\n", "\r")):
            content = raw_line[:-1]
            content_end = end - 1
        else:
            content = raw_line
            content_end = end
        spans.append(_LineSpan(start=start, content_end=content_end, end=end, content=content))
    return spans


def parse_document_header(original_text: str) -> tuple[dict[str, str], int]:
    """Parse leading ``KEY: VALUE`` metadata lines without modifying original text.

    Returns:
        Tuple of ``(metadata_dict, first_non_header_line_index)`` where keys are
        uppercase stripped strings.
    """
    lines = _split_lines_with_offsets(original_text)
    header: dict[str, str] = {}
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if line.content.strip() == "":
            idx += 1
            break
        if _VALID_SECTION_PATTERN.match(line.content) or _MALFORMED_HEADING_PATTERN.match(line.content):
            break
        match = _HEADER_LINE_PATTERN.match(line.content)
        if not match:
            break
        key = match.group("key").strip().upper()
        value = match.group("value").strip()
        header[key] = value
        idx += 1
    return header, idx


def _trim_blank_lines(lines: list[_LineSpan]) -> list[_LineSpan]:
    """Trim leading and trailing blank lines while keeping exact internal lines untouched."""
    first = 0
    while first < len(lines) and lines[first].content.strip() == "":
        first += 1
    last = len(lines)
    while last > first and lines[last - 1].content.strip() == "":
        last -= 1
    return lines[first:last]


def _build_section(
    document_id: str,
    original_text: str,
    section_number: str,
    heading: str,
    sequence_order: int,
    start_offset: int,
    body_lines: list[_LineSpan],
    *,
    is_intro: bool = False,
) -> ExtractedSection:
    trimmed = _trim_blank_lines(body_lines)
    if not trimmed:
        label = "introductory text" if is_intro else f"section '{document_id}:{section_number}'"
        raise SectionExtractionError(f"{document_id}: {label} has an empty body.")

    body_start = trimmed[0].start
    body_end = trimmed[-1].content_end
    end_offset = body_end

    if is_intro:
        start_offset = body_start

    source_text = original_text[start_offset:end_offset]
    body_text = original_text[body_start:body_end]

    section_ref = f"{document_id}:{section_number}"
    return ExtractedSection(
        section_ref=section_ref,
        section_number=section_number,
        heading=heading,
        sequence_order=sequence_order,
        start_offset=start_offset,
        end_offset=end_offset,
        source_text=source_text,
        body_start_offset=body_start,
        body_end_offset=body_end,
        body_text=body_text,
        is_intro=is_intro,
    )


def extract_sections(document_id: str, original_text: str) -> list[ExtractedSection]:
    """Deterministically extract all sections from original unmodified document text.

    Handles:
        - Leading metadata header block (skipped cleanly from section body text).
        - Document-level introductory text before the first section (preserved as
          ``<DOC-ID>:INTRO`` so no content is silently lost).
        - Arbitrary section counts and nested numbering (e.g. ``1``, ``1.1``, ``1.2.3``).
        - Multi-line section bodies including embedded adversarial content verbatim.
        - Malformed section headings, duplicate section numbers, empty bodies,
          and missing numbered sections (all raise ``SectionExtractionError``).
    """
    if not original_text or not original_text.strip():
        raise SectionExtractionError(f"{document_id}: document content is empty.")

    lines = _split_lines_with_offsets(original_text)
    _, start_line_idx = parse_document_header(original_text)

    sections: list[ExtractedSection] = []
    seen_numbers: set[str] = set()
    intro_lines: list[_LineSpan] = []

    current_number: str | None = None
    current_heading: str = ""
    current_start_offset: int = 0
    current_body_lines: list[_LineSpan] = []
    numbered_count = 0

    def _flush_current() -> None:
        nonlocal current_number, current_heading, current_start_offset, current_body_lines
        if current_number is None:
            return
        section = _build_section(
            document_id=document_id,
            original_text=original_text,
            section_number=current_number,
            heading=current_heading,
            sequence_order=len(sections),
            start_offset=current_start_offset,
            body_lines=current_body_lines,
            is_intro=False,
        )
        sections.append(section)
        current_number = None
        current_heading = ""
        current_start_offset = 0
        current_body_lines = []

    for line in lines[start_line_idx:]:
        valid_match = _VALID_SECTION_PATTERN.match(line.content)
        if valid_match:
            if current_number is None:
                trimmed_intro = _trim_blank_lines(intro_lines)
                if trimmed_intro:
                    sections.append(
                        _build_section(
                            document_id=document_id,
                            original_text=original_text,
                            section_number=INTRO_SECTION_NUMBER,
                            heading="Introduction",
                            sequence_order=len(sections),
                            start_offset=trimmed_intro[0].start,
                            body_lines=trimmed_intro,
                            is_intro=True,
                        )
                    )
                    intro_lines = []
            else:
                _flush_current()

            number = valid_match.group("number")
            heading = (valid_match.group("heading") or "").strip()
            if number in seen_numbers:
                raise SectionExtractionError(
                    f"{document_id}: duplicate section number '{number}' detected."
                )
            seen_numbers.add(number)
            numbered_count += 1
            current_number = number
            current_heading = heading
            current_start_offset = line.start
            current_body_lines = []
            continue

        if _MALFORMED_HEADING_PATTERN.match(line.content):
            raise SectionExtractionError(
                f"{document_id}: malformed section heading at offset {line.start}: "
                f"{line.content!r}."
            )

        if current_number is None:
            intro_lines.append(line)
        else:
            current_body_lines.append(line)

    _flush_current()

    if numbered_count == 0:
        raise SectionExtractionError(
            f"{document_id}: no valid numbered SECTION headings found in document."
        )

    for section in sections:
        verification = verify_section_offsets(original_text, section)
        if not (verification.in_bounds and verification.matches_source and verification.body_matches_source):
            raise SectionExtractionError(
                f"{document_id}: offset verification failed for section '{section.section_ref}'."
            )

    return sections


def verify_section_offsets(
    original_text: str,
    section: ExtractedSection,
) -> OffsetVerificationResult:
    """Independently verify that a section's offsets reproduce exact source text."""
    text_len = len(original_text)
    in_bounds = (
        0 <= section.start_offset < section.end_offset <= text_len
        and section.start_offset <= section.body_start_offset < section.body_end_offset <= section.end_offset
    )
    if not in_bounds:
        return OffsetVerificationResult(
            section_ref=section.section_ref,
            start_offset=section.start_offset,
            end_offset=section.end_offset,
            in_bounds=False,
            matches_source=False,
            body_matches_source=False,
            expected_length=len(section.source_text),
            actual_length=0,
        )

    sliced_source = original_text[section.start_offset : section.end_offset]
    sliced_body = original_text[section.body_start_offset : section.body_end_offset]
    return OffsetVerificationResult(
        section_ref=section.section_ref,
        start_offset=section.start_offset,
        end_offset=section.end_offset,
        in_bounds=True,
        matches_source=(sliced_source == section.source_text),
        body_matches_source=(sliced_body == section.body_text),
        expected_length=len(section.source_text),
        actual_length=len(sliced_source),
    )
