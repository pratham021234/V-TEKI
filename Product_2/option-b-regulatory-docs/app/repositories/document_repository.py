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
