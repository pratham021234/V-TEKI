"""SQLAlchemy repository for the persistent mandatory obligation register."""

from __future__ import annotations

from collections import Counter

from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.obligation import Obligation
from app.schemas.obligation_registry import ObligationQueryFilters, ObligationSummaryCounts

_SORT_COLUMN_MAP = {
    "obligation_id": Obligation.obligation_id,
    "document_id": Obligation.document_id,
    "section_ref": Obligation.section_ref,
    "confidence": Obligation.confidence,
    "review_status": Obligation.review_status,
    "deadline_type": Obligation.deadline_type,
    "created_at": Obligation.created_at,
    "updated_at": Obligation.updated_at,
}


def get_by_obligation_id(session: Session, obligation_id: str) -> Obligation | None:
    """Look up a persisted obligation by its stable logical obligation_id."""
    return session.scalar(select(Obligation).where(Obligation.obligation_id == obligation_id))


def get_by_statement_id(session: Session, statement_id: str) -> Obligation | None:
    """Look up a persisted obligation by its originating Phase 3 statement_id."""
    return session.scalar(select(Obligation).where(Obligation.statement_id == statement_id))


def get_authorized_obligation(
    session: Session,
    obligation_id: str,
    allowed_levels: tuple[str, ...],
) -> tuple[Obligation, str] | None:
    """Fetch an obligation only when its parent document is authorized in SQL."""
    if not allowed_levels:
        return None
    row = session.execute(
        select(Obligation, Document.access_level)
        .join(Document, Document.document_id == Obligation.document_id)
        .where(
            Obligation.obligation_id == obligation_id,
            Document.access_level.in_(list(allowed_levels)),
        )
    ).first()
    if row is None:
        return None
    return row[0], row[1]


def list_all_obligations(session: Session) -> list[Obligation]:
    """Return all persisted obligations ordered deterministically by obligation_id."""
    return list(session.scalars(select(Obligation).order_by(Obligation.obligation_id)).all())


def add_obligation(session: Session, obligation: Obligation) -> None:
    """Stage a new obligation row inside the active transaction."""
    session.add(obligation)
    session.flush()


def query_obligations(
    session: Session,
    filters: ObligationQueryFilters,
) -> tuple[list[tuple[Obligation, str]], int, ObligationSummaryCounts]:
    """Query obligations with SQL filtering, deterministic sorting, pagination, and counts."""
    base_stmt = select(Obligation, Document.access_level).join(
        Document, Document.document_id == Obligation.document_id
    )

    if filters.document_id is not None:
        base_stmt = base_stmt.where(Obligation.document_id == filters.document_id)
    if filters.section_ref is not None:
        base_stmt = base_stmt.where(Obligation.section_ref == filters.section_ref)
    if filters.obligation_type is not None:
        base_stmt = base_stmt.where(Obligation.obligation_type == filters.obligation_type)
    if filters.review_status is not None:
        base_stmt = base_stmt.where(Obligation.review_status == filters.review_status)
    if filters.confidence_level is not None:
        base_stmt = base_stmt.where(Obligation.confidence_level == filters.confidence_level.value)
    if filters.review_required is not None:
        base_stmt = base_stmt.where(Obligation.review_required.is_(filters.review_required))
    if filters.has_deadline is True:
        base_stmt = base_stmt.where(Obligation.deadline_text.is_not(None))
    elif filters.has_deadline is False:
        base_stmt = base_stmt.where(Obligation.deadline_text.is_(None))
    if filters.deadline_type is not None:
        base_stmt = base_stmt.where(Obligation.deadline_type == filters.deadline_type.value)
    if filters.allowed_access_levels is not None:
        base_stmt = base_stmt.where(Document.access_level.in_(list(filters.allowed_access_levels)))

    sort_col = _SORT_COLUMN_MAP[filters.sort_by]
    order_fn = asc if filters.sort_order == "asc" else desc
    # Deterministic tie-breaker guarantees stable ordering across paginated reads.
    ordered_stmt = base_stmt.order_by(order_fn(sort_col), asc(Obligation.obligation_id))

    all_matching = list(session.execute(ordered_stmt).all())
    total = len(all_matching)

    by_type: Counter[str] = Counter()
    by_status: Counter[str] = Counter()
    by_deadline: Counter[str] = Counter()
    by_conf: Counter[str] = Counter()
    review_req_count = 0
    with_dl_count = 0

    for obl, _access in all_matching:
        by_type[obl.obligation_type] += 1
        by_status[obl.review_status] += 1
        if obl.deadline_type:
            by_deadline[obl.deadline_type] += 1
        if obl.confidence_level:
            by_conf[obl.confidence_level] += 1
        if obl.review_required:
            review_req_count += 1
        if obl.deadline_text is not None:
            with_dl_count += 1

    summary = ObligationSummaryCounts(
        total=total,
        by_type=dict(sorted(by_type.items())),
        by_review_status=dict(sorted(by_status.items())),
        by_deadline_type=dict(sorted(by_deadline.items())),
        by_confidence_level=dict(sorted(by_conf.items())),
        review_required_count=review_req_count,
        with_deadline_count=with_dl_count,
    )

    page = [
        (row[0], row[1])
        for row in all_matching[filters.offset : filters.offset + filters.limit]
    ]
    return page, total, summary
