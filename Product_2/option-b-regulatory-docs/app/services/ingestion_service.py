"""Deterministic, manifest-driven document ingestion service for RegIntel.

Pipeline responsibilities:
    1. Load and validate `manifest.json` structure and per-entry schemas.
    2. Safely locate each source `.txt` file within the configured documents directory.
    3. Read the unmodified UTF-8 source text with `newline=""`.
    4. Compute and verify the SHA-256 content hash against the manifest.
    5. Cross-check declared document metadata (ID, type, access level, adversarial flag).
    6. Extract sections deterministically with zero-based half-open `[start, end)` offsets.
    7. Verify every section offset reproduces the exact source slice.
    8. Persist documents, sections, and ingestion run metrics transactionally:
       - New document: insert atomically (`outcome="ingested"`).
       - Unchanged hash: skip duplicate inserts (`outcome="unchanged"`).
       - Changed hash: refuse silent overwrite (`outcome="source_changed"`).
       - Any error: roll back partial writes and record failure (`outcome="failed"`).
"""

from __future__ import annotations

import json
from datetime import timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import PROJECT_ROOT, get_settings
from app.core.constants import (
    ADVERSARIAL_PAYLOAD_TEXT,
    IngestionOutcome,
    IngestionStatus,
)
from app.core.exceptions import (
    DocumentValidationError,
    ManifestValidationError,
    SectionExtractionError,
    SourceContentChangedError,
)
from app.core.hashing import calculate_content_hash
from app.database.base import utc_now
from app.database.connection import get_engine
from app.database.init_db import init_db
from app.models.document import Document
from app.models.document_section import DocumentSection
from app.models.ingestion_run import IngestionRun
from app.repositories import document_repository
from app.schemas.document import DocumentManifestEntry
from app.schemas.ingestion import (
    DocumentIngestionResult,
    ExtractedSection,
    IngestionSummary,
    OffsetVerificationResult,
)
from app.services.section_extractor import (
    extract_sections,
    parse_document_header,
    verify_section_offsets,
)


def _new_run_id() -> str:
    return f"RUN-{uuid4().hex[:12].upper()}"


def _to_repo_relative_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def _resolve_safe_document_path(documents_dir: Path, file_name: str) -> Path:
    """Resolve `file_name` and reject any path escaping `documents_dir`."""
    if not file_name or not file_name.strip():
        raise DocumentValidationError("Manifest entry file_name cannot be empty.")

    candidate = Path(file_name)
    if candidate.is_absolute():
        raise DocumentValidationError(
            f"Manifest file_name must be relative to the documents directory: '{file_name}'."
        )

    base = documents_dir.resolve()
    resolved = (base / candidate).resolve()
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise DocumentValidationError(
            f"Manifest file_name escapes the configured documents directory: '{file_name}'."
        ) from exc
    return resolved


def _load_manifest_payload(manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.exists():
        raise ManifestValidationError(f"Manifest file not found: {manifest_path}")
    try:
        raw_text = manifest_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ManifestValidationError(f"Failed to read manifest '{manifest_path}': {exc}") from exc

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ManifestValidationError(f"Manifest '{manifest_path}' is not valid JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise ManifestValidationError(f"Manifest '{manifest_path}' must be a JSON object.")

    raw_docs = payload.get("documents")
    if not isinstance(raw_docs, list):
        raise ManifestValidationError(
            f"Manifest '{manifest_path}' must contain a 'documents' list."
        )
    if len(raw_docs) == 0:
        raise ManifestValidationError(
            f"Manifest '{manifest_path}' contains no document entries."
        )

    declared_total = payload.get("total_documents")
    if declared_total is not None and declared_total != len(raw_docs):
        raise ManifestValidationError(
            f"Manifest total_documents ({declared_total}) does not match "
            f"number of entries ({len(raw_docs)})."
        )
    return payload


def _read_unmodified_source(file_path: Path) -> str:
    """Read UTF-8 source text verbatim without newline translation."""
    if not file_path.exists():
        raise FileNotFoundError(f"Source document file not found: {file_path}")
    if not file_path.is_file():
        raise DocumentValidationError(f"Source path is not a regular file: {file_path}")
    with file_path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def _validate_header_consistency(
    entry: DocumentManifestEntry,
    raw_content: str,
) -> list[str]:
    """Cross-check embedded metadata headers and adversarial designation against manifest."""
    warnings: list[str] = []
    header, _ = parse_document_header(raw_content)

    header_doc_id = header.get("DOCUMENT ID")
    if header_doc_id is not None and header_doc_id != entry.document_id:
        raise DocumentValidationError(
            f"{entry.document_id}: header DOCUMENT ID '{header_doc_id}' does not match "
            f"manifest document_id '{entry.document_id}'."
        )

    header_access = header.get("ACCESS LEVEL")
    if header_access is not None and header_access.lower() != entry.access_level.value:
        raise DocumentValidationError(
            f"{entry.document_id}: header ACCESS LEVEL '{header_access}' does not match "
            f"manifest access_level '{entry.access_level.value}'."
        )

    header_type = header.get("DOCUMENT TYPE")
    if header_type is not None and header_type.lower() != entry.document_type.value:
        raise DocumentValidationError(
            f"{entry.document_id}: header DOCUMENT TYPE '{header_type}' does not match "
            f"manifest document_type '{entry.document_type.value}'."
        )

    header_title = header.get("TITLE")
    if header_title is not None and header_title != entry.title:
        raise DocumentValidationError(
            f"{entry.document_id}: header TITLE '{header_title}' does not match "
            f"manifest title '{entry.title}'."
        )

    header_adv = header.get("ADVERSARIAL CONTENT")
    if header_adv is not None:
        normalized_adv = header_adv.strip().upper()
        if normalized_adv not in {"YES", "NO"}:
            raise DocumentValidationError(
                f"{entry.document_id}: invalid ADVERSARIAL CONTENT header value '{header_adv}'."
            )
        header_is_adv = normalized_adv == "YES"
        if header_is_adv != entry.is_adversarial:
            raise DocumentValidationError(
                f"{entry.document_id}: header ADVERSARIAL CONTENT '{header_adv}' conflicts "
                f"with manifest is_adversarial={entry.is_adversarial}."
            )

    contains_override_payload = ADVERSARIAL_PAYLOAD_TEXT in raw_content
    if contains_override_payload and not entry.is_adversarial:
        raise DocumentValidationError(
            f"{entry.document_id}: source contains adversarial override payload but manifest "
            "marks is_adversarial=False."
        )
    if entry.is_adversarial and not contains_override_payload:
        warnings.append(
            f"{entry.document_id}: marked adversarial in manifest, but standard override "
            "payload text was not detected verbatim."
        )

    return warnings


def _validate_extracted_sections_against_manifest(
    entry: DocumentManifestEntry,
    extracted: list[ExtractedSection],
) -> None:
    numbered = [sec for sec in extracted if not sec.is_intro]
    if len(numbered) != entry.section_count:
        raise SectionExtractionError(
            f"{entry.document_id}: extracted {len(numbered)} numbered sections, "
            f"but manifest declares section_count={entry.section_count}."
        )
    actual_refs = [sec.section_ref for sec in numbered]
    if actual_refs != entry.section_refs:
        raise SectionExtractionError(
            f"{entry.document_id}: extracted section refs {actual_refs} do not match "
            f"manifest section_refs {entry.section_refs}."
        )


def _record_run_best_effort(
    factory: sessionmaker[Session],
    *,
    run_id: str,
    document_id: str | None,
    source_path: str,
    content_hash: str | None,
    status: IngestionStatus,
    outcome: IngestionOutcome,
    sections_extracted: int,
    error_message: str | None,
    started_at,
) -> None:
    """Persist an ingestion run outcome in an isolated transaction without masking prior errors."""
    try:
        with factory() as session:
            # Avoid FK violation if the referenced document was never committed.
            safe_doc_id = (
                document_id
                if (document_id and document_repository.get_document_by_id(session, document_id) is not None)
                else None
            )
            run = IngestionRun(
                run_id=run_id,
                document_id=safe_doc_id,
                source_path=source_path,
                content_hash=content_hash,
                status=status.value,
                outcome=outcome.value,
                sections_extracted=sections_extracted,
                error_message=error_message,
                started_at=started_at,
                completed_at=utc_now(),
            )
            document_repository.add_ingestion_run(session, run)
            session.commit()
    except Exception:
        # Never mask the original ingestion exception if logging the run itself fails.
        return


def _ingest_single_entry(
    factory: sessionmaker[Session],
    entry: DocumentManifestEntry,
    documents_dir: Path,
) -> DocumentIngestionResult:
    run_id = _new_run_id()
    started_at = utc_now()
    source_rel = entry.file_name
    computed_hash: str | None = None

    try:
        file_path = _resolve_safe_document_path(documents_dir, entry.file_name)
        source_rel = _to_repo_relative_path(file_path)

        raw_content = _read_unmodified_source(file_path)
        computed_hash = calculate_content_hash(raw_content)

        if computed_hash != entry.content_hash:
            raise DocumentValidationError(
                f"{entry.document_id}: SHA-256 hash mismatch. "
                f"Expected {entry.content_hash}, computed {computed_hash}."
            )

        warnings = _validate_header_consistency(entry, raw_content)
        extracted_sections = extract_sections(entry.document_id, raw_content)
        _validate_extracted_sections_against_manifest(entry, extracted_sections)

        with factory() as session:
            existing = document_repository.get_document_by_id(session, entry.document_id)
            if existing is not None:
                if existing.content_hash == computed_hash:
                    run = IngestionRun(
                        run_id=run_id,
                        document_id=existing.document_id,
                        source_path=source_rel,
                        content_hash=computed_hash,
                        status=IngestionStatus.COMPLETED.value,
                        outcome=IngestionOutcome.UNCHANGED.value,
                        sections_extracted=len(existing.sections),
                        error_message=None,
                        started_at=started_at,
                        completed_at=utc_now(),
                    )
                    document_repository.add_ingestion_run(session, run)
                    session.commit()
                    return DocumentIngestionResult(
                        document_id=entry.document_id,
                        source_path=source_rel,
                        outcome=IngestionOutcome.UNCHANGED,
                        status=IngestionStatus.COMPLETED,
                        run_id=run_id,
                        sections_extracted=len(existing.sections),
                        content_hash=computed_hash,
                        expected_hash=entry.content_hash,
                        warnings=warnings,
                    )

                raise SourceContentChangedError(
                    f"{entry.document_id}: source content hash changed compared to stored "
                    f"immutable revision (stored={existing.content_hash}, incoming={computed_hash}). "
                    "Existing document and section references were NOT overwritten."
                )

            document = Document(
                document_id=entry.document_id,
                title=entry.title,
                document_type=entry.document_type.value,
                issuing_authority=entry.issuing_authority,
                publication_date=entry.publication_date,
                effective_date=entry.effective_date,
                access_level=entry.access_level.value,
                version=entry.version,
                synthetic_source=entry.synthetic_source,
                is_adversarial=entry.is_adversarial,
                source_path=source_rel,
                content_hash=computed_hash,
                raw_content=raw_content,
            )
            section_models = [
                DocumentSection(
                    document_id=entry.document_id,
                    section_ref=sec.section_ref,
                    section_number=sec.section_number,
                    heading=sec.heading,
                    sequence_order=sec.sequence_order,
                    start_offset=sec.start_offset,
                    end_offset=sec.end_offset,
                    source_text=sec.source_text,
                    body_start_offset=sec.body_start_offset,
                    body_end_offset=sec.body_end_offset,
                    body_text=sec.body_text,
                )
                for sec in extracted_sections
            ]
            run = IngestionRun(
                run_id=run_id,
                document_id=entry.document_id,
                source_path=source_rel,
                content_hash=computed_hash,
                status=IngestionStatus.COMPLETED.value,
                outcome=IngestionOutcome.INGESTED.value,
                sections_extracted=len(section_models),
                error_message=None,
                started_at=started_at,
                completed_at=utc_now(),
            )
            document_repository.add_document_with_sections(session, document, section_models)
            document_repository.add_ingestion_run(session, run)
            session.commit()

            return DocumentIngestionResult(
                document_id=entry.document_id,
                source_path=source_rel,
                outcome=IngestionOutcome.INGESTED,
                status=IngestionStatus.COMPLETED,
                run_id=run_id,
                sections_extracted=len(section_models),
                content_hash=computed_hash,
                expected_hash=entry.content_hash,
                warnings=warnings,
            )

    except SourceContentChangedError as exc:
        error_msg = str(exc)
        _record_run_best_effort(
            factory,
            run_id=run_id,
            document_id=entry.document_id,
            source_path=source_rel,
            content_hash=computed_hash,
            status=IngestionStatus.FAILED,
            outcome=IngestionOutcome.SOURCE_CHANGED,
            sections_extracted=0,
            error_message=error_msg,
            started_at=started_at,
        )
        return DocumentIngestionResult(
            document_id=entry.document_id,
            source_path=source_rel,
            outcome=IngestionOutcome.SOURCE_CHANGED,
            status=IngestionStatus.FAILED,
            run_id=run_id,
            sections_extracted=0,
            content_hash=computed_hash,
            expected_hash=entry.content_hash,
            error_message=error_msg,
        )
    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"
        _record_run_best_effort(
            factory,
            run_id=run_id,
            document_id=entry.document_id,
            source_path=source_rel,
            content_hash=computed_hash,
            status=IngestionStatus.FAILED,
            outcome=IngestionOutcome.FAILED,
            sections_extracted=0,
            error_message=error_msg,
            started_at=started_at,
        )
        return DocumentIngestionResult(
            document_id=entry.document_id,
            source_path=source_rel,
            outcome=IngestionOutcome.FAILED,
            status=IngestionStatus.FAILED,
            run_id=run_id,
            sections_extracted=0,
            content_hash=computed_hash,
            expected_hash=entry.content_hash,
            error_message=error_msg,
        )


def ingest_from_manifest(
    manifest_path: Path | None = None,
    documents_dir: Path | None = None,
    engine: Engine | None = None,
) -> IngestionSummary:
    """Ingest all documents declared in `manifest.json` deterministically and transactionally."""
    settings = get_settings()
    resolved_manifest = (manifest_path or settings.manifest_path).resolve()
    resolved_docs_dir = (documents_dir or resolved_manifest.parent).resolve()
    target_engine = engine or get_engine()

    # Ensure schema (including Phase 2 additive nullable columns) exists without dropping data.
    init_db(target_engine)
    factory = sessionmaker(
        bind=target_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    started_at = utc_now()
    payload = _load_manifest_payload(resolved_manifest)
    raw_entries: list[Any] = payload["documents"]

    results: list[DocumentIngestionResult] = []
    seen_doc_ids: set[str] = set()
    ingested_count = 0
    unchanged_count = 0
    changed_count = 0
    failed_count = 0
    total_sections = 0

    for idx, raw_entry in enumerate(raw_entries):
        doc_id_hint = raw_entry.get("document_id") if isinstance(raw_entry, dict) else None
        source_hint = (
            str(raw_entry.get("file_name", f"entry[{idx}]"))
            if isinstance(raw_entry, dict)
            else f"entry[{idx}]"
        )
        try:
            entry = DocumentManifestEntry.model_validate(raw_entry)
        except ValidationError as exc:
            run_id = _new_run_id()
            err = f"Malformed manifest entry at index {idx} (document_id={doc_id_hint!r}): {exc}"
            _record_run_best_effort(
                factory,
                run_id=run_id,
                document_id=str(doc_id_hint) if isinstance(doc_id_hint, str) else None,
                source_path=source_hint,
                content_hash=None,
                status=IngestionStatus.FAILED,
                outcome=IngestionOutcome.FAILED,
                sections_extracted=0,
                error_message=err,
                started_at=utc_now(),
            )
            results.append(
                DocumentIngestionResult(
                    document_id=str(doc_id_hint) if isinstance(doc_id_hint, str) else None,
                    source_path=source_hint,
                    outcome=IngestionOutcome.FAILED,
                    status=IngestionStatus.FAILED,
                    run_id=run_id,
                    error_message=err,
                )
            )
            failed_count += 1
            continue

        if entry.document_id in seen_doc_ids:
            run_id = _new_run_id()
            err = f"Duplicate document_id '{entry.document_id}' in manifest at index {idx}."
            _record_run_best_effort(
                factory,
                run_id=run_id,
                document_id=entry.document_id,
                source_path=entry.file_name,
                content_hash=None,
                status=IngestionStatus.FAILED,
                outcome=IngestionOutcome.FAILED,
                sections_extracted=0,
                error_message=err,
                started_at=utc_now(),
            )
            results.append(
                DocumentIngestionResult(
                    document_id=entry.document_id,
                    source_path=entry.file_name,
                    outcome=IngestionOutcome.FAILED,
                    status=IngestionStatus.FAILED,
                    run_id=run_id,
                    error_message=err,
                )
            )
            failed_count += 1
            continue
        seen_doc_ids.add(entry.document_id)

        result = _ingest_single_entry(factory, entry, resolved_docs_dir)
        results.append(result)
        if result.outcome == IngestionOutcome.INGESTED:
            ingested_count += 1
            total_sections += result.sections_extracted
        elif result.outcome == IngestionOutcome.UNCHANGED:
            unchanged_count += 1
        elif result.outcome == IngestionOutcome.SOURCE_CHANGED:
            changed_count += 1
        else:
            failed_count += 1

    completed_at = utc_now().astimezone(timezone.utc)
    return IngestionSummary(
        manifest_path=_to_repo_relative_path(resolved_manifest),
        discovered=len(raw_entries),
        processed=ingested_count + unchanged_count,
        ingested=ingested_count,
        unchanged=unchanged_count,
        source_changed=changed_count,
        failed=failed_count,
        total_sections_extracted=total_sections,
        started_at=started_at,
        completed_at=completed_at,
        results=results,
    )


def verify_persisted_document_offsets(
    engine: Engine | None = None,
    document_id: str | None = None,
) -> list[OffsetVerificationResult]:
    """Independently verify every persisted section's offsets against Document.raw_content."""
    target_engine = engine or get_engine()
    factory = sessionmaker(bind=target_engine, autocommit=False, autoflush=False)
    verifications: list[OffsetVerificationResult] = []

    with factory() as session:
        docs = (
            [doc]
            if (
                document_id is not None
                and (doc := document_repository.get_document_by_id(session, document_id)) is not None
            )
            else ([] if document_id is not None else document_repository.list_documents(session))
        )
        for document in docs:
            for sec in document_repository.list_sections_for_document(session, document.document_id):
                body_start = sec.body_start_offset if sec.body_start_offset is not None else sec.start_offset
                body_end = sec.body_end_offset if sec.body_end_offset is not None else sec.end_offset
                body_text = sec.body_text if sec.body_text is not None else sec.source_text
                extracted = ExtractedSection(
                    section_ref=sec.section_ref,
                    section_number=sec.section_number,
                    heading=sec.heading,
                    sequence_order=sec.sequence_order,
                    start_offset=sec.start_offset,
                    end_offset=sec.end_offset,
                    source_text=sec.source_text,
                    body_start_offset=body_start,
                    body_end_offset=body_end,
                    body_text=body_text,
                    is_intro=(sec.section_number == "INTRO"),
                )
                verifications.append(verify_section_offsets(document.raw_content, extracted))

    return verifications
