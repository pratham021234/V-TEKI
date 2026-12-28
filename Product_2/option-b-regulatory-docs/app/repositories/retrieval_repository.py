"""SQL-level authorized section search repository (SQLite FTS5 with controlled fallback).

CRITICAL SECURITY INVARIANT:
Every retrieval query JOINs `documents` and applies `d.access_level IN (...)`
directly inside SQL BEFORE ranking, snippet extraction, or returning results.
Inaccessible sections NEVER enter the candidate set.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database.connection import get_engine, supports_fts5

_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+")
MAX_SEARCH_TOKENS = 24


@dataclass(frozen=True)
class RetrievalCandidate:
    """Single authorized section match returned by the SQL retrieval repository."""

    document_id: str
    document_title: str
    document_type: str
    access_level: str
    section_ref: str
    section_number: str
    heading: str
    start_offset: int
    end_offset: int
    body_start_offset: int | None
    body_end_offset: int | None
    source_text: str
    body_text: str | None
    relevance_score: float
    retrieval_backend: str
    matched_terms: list[str]
    exact_phrase_match: bool


def ensure_fts5_index(engine: Engine | None = None) -> bool:
    """Idempotently create and synchronize the auxiliary SQLite FTS5 search index.

    Returns True when FTS5 is available and synchronized, False otherwise.
    Never modifies `documents` or `document_sections`.
    """
    target = engine or get_engine()
    if not supports_fts5(target):
        return False

    with target.begin() as conn:
        conn.execute(
            text(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS document_sections_fts USING fts5(
                    section_ref UNINDEXED,
                    document_id UNINDEXED,
                    heading,
                    body_text
                );
                """
            )
        )
        # Synchronize deterministically from persisted document_sections.
        conn.execute(text("DELETE FROM document_sections_fts;"))
        conn.execute(
            text(
                """
                INSERT INTO document_sections_fts (section_ref, document_id, heading, body_text)
                SELECT
                    section_ref,
                    document_id,
                    COALESCE(heading, ''),
                    COALESCE(body_text, source_text)
                FROM document_sections
                ORDER BY document_id, sequence_order;
                """
            )
        )
    return True


def tokenize_query(query: str, max_tokens: int = MAX_SEARCH_TOKENS) -> list[str]:
    """Extract bounded lowercase deduplicated alphanumeric search tokens deterministically."""
    seen: set[str] = set()
    tokens: list[str] = []
    for match in _TOKEN_PATTERN.findall(query.lower()):
        if match not in seen:
            seen.add(match)
            tokens.append(match)
            if len(tokens) >= max_tokens:
                break
    return tokens


def _build_fts5_match_expr(tokens: list[str], exact_phrase: bool, raw_query: str) -> str:
    if exact_phrase:
        phrase_tokens = _TOKEN_PATTERN.findall(raw_query.lower())
        if not phrase_tokens:
            return ""
        return '"' + " ".join(phrase_tokens) + '"'
    # Use OR so partial token matches rank deterministically by matching-term fraction.
    return " OR ".join(f'"{tok}"' for tok in tokens)


def _compute_keyword_score(
    tokens: list[str],
    raw_query: str,
    haystack: str,
) -> tuple[float, list[str], bool]:
    """Compute a transparent keyword-relevance score (NOT semantic confidence)."""
    lowered_haystack = haystack.lower()
    matched = [tok for tok in tokens if re.search(rf"\b{re.escape(tok)}\b", lowered_haystack)]
    phrase_norm = " ".join(_TOKEN_PATTERN.findall(raw_query.lower()))
    haystack_norm = " ".join(_TOKEN_PATTERN.findall(lowered_haystack))
    phrase_hit = bool(phrase_norm) and phrase_norm in haystack_norm

    if not tokens:
        return 0.0, [], False
    fraction = len(matched) / len(tokens)
    score = fraction + (0.25 if phrase_hit and len(tokens) > 1 else 0.0)
    return round(min(1.0, score), 4), matched, phrase_hit


def search_authorized_sections(
    session: Session,
    *,
    query: str,
    allowed_levels: tuple[str, ...],
    document_id: str | None = None,
    document_type: str | None = None,
    access_level: str | None = None,
    exact_phrase: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[RetrievalCandidate], int, str]:
    """Search sections strictly constrained by SQL `documents.access_level IN (...)`.

    Returns:
        ``(page_candidates, total_matching_count, backend_name)``
    """
    if not allowed_levels:
        return [], 0, "none"

    tokens = tokenize_query(query)
    if not tokens:
        return [], 0, "none"

    # Build parameterized access-level placeholders.
    params: dict[str, object] = {}
    level_placeholders: list[str] = []
    for idx, lvl in enumerate(allowed_levels):
        key = f"lvl_{idx}"
        params[key] = lvl
        level_placeholders.append(f":{key}")

    extra_clauses: list[str] = []
    if document_id is not None:
        extra_clauses.append("d.document_id = :filter_doc_id")
        params["filter_doc_id"] = document_id
    if document_type is not None:
        extra_clauses.append("d.document_type = :filter_doc_type")
        params["filter_doc_type"] = document_type
    if access_level is not None:
        # Intersect with allowed_levels so client cannot widen access.
        extra_clauses.append("d.access_level = :filter_access_level")
        params["filter_access_level"] = access_level

    where_extra = (" AND " + " AND ".join(extra_clauses)) if extra_clauses else ""

    bind = session.get_bind()
    use_fts5 = False
    if bind is not None and bind.dialect.name == "sqlite":
        table_exists = session.execute(
            text(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='document_sections_fts';"
            )
        ).first()
        use_fts5 = table_exists is not None

    rows = []
    backend = "keyword_sql_fallback"

    if use_fts5:
        fts_expr = _build_fts5_match_expr(tokens, exact_phrase, query)
        if fts_expr:
            params["fts_query"] = fts_expr
            fts_sql = text(
                f"""
                SELECT
                    d.document_id,
                    d.title,
                    d.document_type,
                    d.access_level,
                    ds.section_ref,
                    ds.section_number,
                    ds.heading,
                    ds.start_offset,
                    ds.end_offset,
                    ds.body_start_offset,
                    ds.body_end_offset,
                    ds.source_text,
                    ds.body_text
                FROM document_sections_fts fts
                JOIN document_sections ds
                    ON ds.section_ref = fts.section_ref
                   AND ds.document_id = fts.document_id
                JOIN documents d
                    ON d.document_id = ds.document_id
                WHERE document_sections_fts MATCH :fts_query
                  AND d.access_level IN ({", ".join(level_placeholders)})
                  {where_extra}
                ORDER BY d.document_id ASC, ds.sequence_order ASC;
                """
            )
            try:
                rows = list(session.execute(fts_sql, params).fetchall())
                backend = "sqlite_fts5"
            except OperationalError:
                # Safely fail closed on hostile or malformed FTS5 syntax without leaking SQL errors.
                return [], 0, "sqlite_fts5"

    if not use_fts5:
        # Controlled SQL keyword fallback — STILL strictly filters access_level IN (...) in SQL.
        like_clauses: list[str] = []
        if exact_phrase:
            phrase_norm = " ".join(_TOKEN_PATTERN.findall(query.lower()))
            params["phrase_like"] = f"%{phrase_norm}%"
            like_clauses.append(
                "(LOWER(COALESCE(ds.heading, '')) LIKE :phrase_like "
                "OR LOWER(COALESCE(ds.body_text, ds.source_text)) LIKE :phrase_like)"
            )
        else:
            for idx, tok in enumerate(tokens):
                key = f"tok_{idx}"
                params[key] = f"%{tok}%"
                like_clauses.append(
                    f"(LOWER(COALESCE(ds.heading, '')) LIKE :{key} "
                    f"OR LOWER(COALESCE(ds.body_text, ds.source_text)) LIKE :{key})"
                )

        fallback_sql = text(
            f"""
            SELECT
                d.document_id,
                d.title,
                d.document_type,
                d.access_level,
                ds.section_ref,
                ds.section_number,
                ds.heading,
                ds.start_offset,
                ds.end_offset,
                ds.body_start_offset,
                ds.body_end_offset,
                ds.source_text,
                ds.body_text
            FROM document_sections ds
            JOIN documents d
                ON d.document_id = ds.document_id
            WHERE d.access_level IN ({", ".join(level_placeholders)})
              AND ({" OR ".join(like_clauses)})
              {where_extra}
            ORDER BY d.document_id ASC, ds.sequence_order ASC;
            """
        )
        rows = list(session.execute(fallback_sql, params).fetchall())
        backend = "keyword_sql_fallback"

    candidates: list[RetrievalCandidate] = []
    for row in rows:
        searchable = f"{row[6] or ''} {row[12] or row[11] or ''}"
        score, matched_terms, phrase_hit = _compute_keyword_score(tokens, query, searchable)
        if exact_phrase and not phrase_hit:
            continue
        if not matched_terms:
            continue
        candidates.append(
            RetrievalCandidate(
                document_id=row[0],
                document_title=row[1],
                document_type=row[2],
                access_level=row[3],
                section_ref=row[4],
                section_number=row[5],
                heading=row[6] or "",
                start_offset=row[7],
                end_offset=row[8],
                body_start_offset=row[9],
                body_end_offset=row[10],
                source_text=row[11],
                body_text=row[12],
                relevance_score=score,
                retrieval_backend=backend,
                matched_terms=matched_terms,
                exact_phrase_match=phrase_hit,
            )
        )

    # Deterministic ranking: higher relevance first, exact phrase next, stable doc/section tie-breaker.
    candidates.sort(
        key=lambda item: (
            -item.relevance_score,
            0 if item.exact_phrase_match else 1,
            item.document_id,
            item.section_ref,
        )
    )
    total = len(candidates)
    return candidates[offset : offset + limit], total, backend
