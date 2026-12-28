"""SQLAlchemy repository for documents, sections, and ingestion run records."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.document_section import DocumentSection
from app.models.ingestion_run import IngestionRun


def get_document_by_id(session: Session, document_id: str) -> Document | None:
    """Fetch a persisted Document by its unique logical document_id."""
    return session.scalar(select(Document).where(Document.document_id == document_id))


def list_documents(session: Session) -> list[Document]:
    """Return all persisted documents ordered by document_id."""
    return list(session.scalars(select(Document).order_by(Document.document_id)).all())


def list_sections_for_document(session: Session, document_id: str) -> list[DocumentSection]:
    """Return all persisted sections for a document in sequence order."""
    return list(
        session.scalars(
            select(DocumentSection)
            .where(DocumentSection.document_id == document_id)
            .order_by(DocumentSection.sequence_order)
        ).all()
    )


def add_document_with_sections(
    session: Session,
    document: Document,
    sections: list[DocumentSection],
) -> None:
    """Stage a Document and its DocumentSection rows inside the active transaction."""
    session.add(document)
    session.flush()
    session.add_all(sections)
    session.flush()


def add_ingestion_run(session: Session, run: IngestionRun) -> None:
    """Stage an IngestionRun audit record inside the active transaction."""
    session.add(run)
    session.flush()


def list_ingestion_runs(
    session: Session,
    document_id: str | None = None,
) -> list[IngestionRun]:
    """Return ingestion run history ordered oldest-to-newest."""
    stmt = select(IngestionRun).order_by(IngestionRun.id)
    if document_id is not None:
        stmt = stmt.where(IngestionRun.document_id == document_id)
    return list(session.scalars(stmt).all())


# --- Authorized SQL-level queries (Phase 5 security boundary) ---


def list_authorized_documents(
    session: Session,
    allowed_levels: tuple[str, ...],
    *,
    document_type: str | None = None,
    access_level: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Document], int]:
    """Return documents constrained by SQL-level `access_level IN (...)`."""
    if not allowed_levels:
        return [], 0

    stmt = select(Document).where(Document.access_level.in_(list(allowed_levels)))
    if document_type is not None:
        stmt = stmt.where(Document.document_type == document_type)
    if access_level is not None:
        # Intersect strictly with backend-derived allowed_levels (never expands access).
        stmt = stmt.where(Document.access_level == access_level)

    ordered = list(session.scalars(stmt.order_by(Document.document_id)).all())
    return ordered[offset : offset + limit], len(ordered)


def get_authorized_document(
    session: Session,
    document_id: str,
    allowed_levels: tuple[str, ...],
) -> Document | None:
    """Return a single document only if its access_level is authorized in SQL."""
    if not allowed_levels:
        return None
    return session.scalar(
        select(Document).where(
            Document.document_id == document_id,
            Document.access_level.in_(list(allowed_levels)),
        )
    )


def list_authorized_sections(
    session: Session,
    document_id: str,
    allowed_levels: tuple[str, ...],
) -> list[DocumentSection]:
    """Return ordered sections only when the parent document is authorized in SQL."""
    if not allowed_levels:
        return []
    return list(
        session.scalars(
            select(DocumentSection)
            .join(Document, Document.document_id == DocumentSection.document_id)
            .where(
                DocumentSection.document_id == document_id,
                Document.access_level.in_(list(allowed_levels)),
            )
            .order_by(DocumentSection.sequence_order, DocumentSection.section_ref)
        ).all()
    )


def get_authorized_section(
    session: Session,
    document_id: str,
    section_ref: str,
    allowed_levels: tuple[str, ...],
) -> tuple[DocumentSection, Document] | None:
    """Fetch a section only if it belongs to `document_id` AND that document is authorized."""
    if not allowed_levels:
        return None
    row = session.execute(
        select(DocumentSection, Document)
        .join(Document, Document.document_id == DocumentSection.document_id)
        .where(
            DocumentSection.document_id == document_id,
            DocumentSection.section_ref == section_ref,
            Document.access_level.in_(list(allowed_levels)),
        )
    ).first()
    if row is None:
        return None
    return row[0], row[1]
