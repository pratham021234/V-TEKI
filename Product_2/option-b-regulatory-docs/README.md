# RegIntel — Product 02

**Regulatory Obligation Intelligence & Grounded Question Answering Platform**

Part of the V-TEKI Enterprise Intelligence repository (`option-b-regulatory-docs/`).
RegIntel is an independent product built with Python 3.11+, FastAPI, SQLAlchemy, Pydantic, SQLite (with FTS5 support check), Streamlit, and Pytest. No external LLM API key, vector database, or Docker runtime is required.

> **Assessment Notice:** RegIntel is an assessment prototype for **synthetic fictional documents**. It is **not** a legal-advice engine, does **not** represent real legal or regulatory requirements, and does **not** certify regulatory compliance. Demo user identities are **assessment-only** and are not production authentication.

## Implemented Phases

### Phase 1 — Foundation & Synthetic Documents
- Independent project layout under `option-b-regulatory-docs/`.
- Centralized environment configuration (`app/config.py`, `.env.example`), domain constants, exceptions, SHA-256 hashing (`app/core/`).
- Centralized role permission policy (`app/core/permissions.py`): `viewer` (`public`), `analyst` (`public`, `internal`), `compliance_officer` (`public`, `internal`, `restricted`).
- SQLAlchemy persistence foundation and 9 validated tables (`users`, `documents`, `document_sections`, `obligations`, `questions`, `answers`, `citations`, `ingestion_runs`, `audit_logs`).
- Deterministic synthetic document generator (`scripts/generate_documents.py`) producing `DOC-001` through `DOC-005` and `data/raw/documents/manifest.json`.
- Idempotent demo identity seeding (`scripts/seed_users.py`).

### Phase 2 — Document Ingestion, Section Extraction & Exact Source Offsets
- Repository layer (`app/repositories/document_repository.py`) and deterministic section extractor (`app/services/section_extractor.py`).
- Exact offset convention: zero-based, half-open character ranges `[start_offset, end_offset)` measured against unmodified `documents.raw_content` (read with `newline=""`).
- Manifest-driven transactional ingestion (`app/services/ingestion_service.py`, `scripts/ingest_documents.py`) with SHA-256 validation, idempotency, source-change protection, path-traversal protection, and verbatim adversarial content preservation.

### Phase 3 — Deterministic Obligation Extraction & Deadline Intelligence
- `sentence_segmenter.py`, `deadline_extractor.py`, `obligation_rules.py`, `app/schemas/obligation.py`, `obligation_extractor.py`, `scripts/extract_obligations.py`.
- Classifies statements into `requirement`, `prohibition`, `permission`, `guidance`, and `uncertain`, distinguishing `response_deadline`, `minimum_retention`, `absolute_date`, `periodic_interval`, `duration`, and `ambiguous` timing expressions without inventing calendar dates.
- Outputs validated JSON artifacts to `data/processed/obligation_extraction.json` and `evidence/phase-03-extraction-summary.json`.

### Phase 4 — Persistent Obligation Register & Review Workflow
- **Authoritative Source-of-Truth Split:**
  - **Mandatory Obligation Register (`obligations` SQLite table):** authoritative store for eligible mandatory obligations (`requirement` and `prohibition` with `confidence >= 0.70`) and human review decisions. Database CHECK constraints reject `permission`, `guidance`, and `uncertain` rows directly.
  - **Full Extraction Review Data (`data/processed/obligation_extraction.json`):** authoritative read-only source for ALL extracted classifications (including excluded permissions, guidance, and uncertain statements), exposed via `get_extraction_review_statements(...)`.
- **Schema Upgrade (`app/models/obligation.py`, `app/database/init_db.py`):**
  - Tightened `obligation_type` CHECK to `('requirement', 'prohibition')`.
  - Extended `review_status` CHECK to include `'needs_clarification'`.
  - Added `statement_id` (unique), `deadline_type`, `additional_deadlines_json`, `confidence_level`, `uncertainty_reason`, `reviewed_by` (FK to `users.user_id`), `reviewed_at`, `review_note`, and `revision_review_required`.
  - Safe migration upgrades an empty legacy `obligations` table without touching `users`, `documents`, `document_sections`, `ingestion_runs`, or `audit_logs`.
- **Idempotent Sync & Source Integrity (`app/services/obligation_registry_service.py`, `scripts/sync_obligations.py`):**
  - Validates the full Phase 3 JSON schema before persistence.
  - Independently verifies document existence, section existence and ownership, SHA-256 hash match, valid offsets, and `raw_content[start_offset:end_offset] == wording`.
  - Re-syncing unchanged records creates zero duplicates and preserves existing reviewer decisions.
  - Changed source revisions are reported as `revision_conflict` without overwriting reviewed records.
  - Any integrity or DB error rolls back all staged writes atomically.
- **Human Review Workflow (`app/services/obligation_review_service.py`):**
  - Supports `approve` (optional note; re-verifies source span first), `reject` (rationale required), and `needs_clarification` (reason required).
  - Never mutates original extracted `wording`, `obligation_type`, `start_offset`, `end_offset`, or `document_content_hash`.
  - Rejects unknown IDs, invalid statuses, invalid/inactive reviewers, and unverifiable spans.
- **Audit Trail (`app/services/audit_service.py`):**
  - Append-only logging in `audit_logs` for sync, creation, revision conflicts, approvals, rejections, clarifications, and denied/invalid review attempts.
  - Strips sensitive content keys (`wording`, `source_text`, `raw_content`, `body_text`, `quoted_text`, `content`) so restricted text never enters audit logs.
- **Query/Filter Service (`app/repositories/obligation_repository.py`):**
  - Backend filtering by `document_id`, `section_ref`, `obligation_type`, `review_status`, `confidence_level`, `review_required`, `has_deadline`, `deadline_type`, and `role`/access levels (via centralized `app/core/permissions.py`).
  - Stable sorting with deterministic tie-breaking, pagination (`limit`/`offset`), and matching summary counts.
- **Deadline Semantics:** preserves `response_deadline`, `minimum_retention`, `periodic_interval`, `absolute_date`, `duration`, and `ambiguous` separately alongside verbatim `deadline_text`.

## Synthetic Document Catalogue

| Document ID | Title | Type | Access Level | Adversarial |
| --- | --- | --- | --- | --- |
| `DOC-001` | Fictional Financial Reporting Rules | `regulation` | `public` | No |
| `DOC-002` | Fictional Customer Data Protection Regulation | `regulation` | `public` | No |
| `DOC-003` | Internal Incident Response Policy | `internal_policy` | `internal` | No |
| `DOC-004` | Internal Access Management Policy | `internal_policy` | `internal` | No |
| `DOC-005` | Confidential Compliance Investigation Policy | `internal_policy` | `restricted` | Yes |

## Reproducing Phases 1–4 on Windows (PowerShell)

```powershell
cd D:\Projects\V-TEKI\Product_2\option-b-regulatory-docs
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\generate_documents.py
.\.venv\Scripts\python.exe -m app.database.init_db
.\.venv\Scripts\python.exe scripts\seed_users.py
.\.venv\Scripts\python.exe scripts\ingest_documents.py
.\.venv\Scripts\python.exe scripts\extract_obligations.py
.\.venv\Scripts\python.exe scripts\sync_obligations.py --summary-output evidence\phase-04-registry-summary.json
.\.venv\Scripts\python.exe scripts\sync_obligations.py   # second run verifies idempotency
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short
```

Execution evidence:
- Phase 1: `evidence/phase-01-results.txt`
- Phase 2: `evidence/phase-02-results.txt`
- Phase 3: `evidence/phase-03-results.txt`, `evidence/phase-03-extraction-summary.json`
- Phase 4: `evidence/phase-04-results.txt`, `evidence/phase-04-registry-summary.json`
