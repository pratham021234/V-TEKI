# RegIntel — Product 02

**Regulatory Obligation Intelligence & Grounded Question Answering Platform**

Part of the V-TEKI Enterprise Intelligence repository (`option-b-regulatory-docs/`).
RegIntel is an independent product built with Python 3.11+, FastAPI, SQLAlchemy, Pydantic, SQLite (with FTS5 support check), Streamlit, and Pytest. No external LLM API key, vector database, or Docker runtime is required.

> **Assessment Notice:** All generated documents are **synthetic assessment data** created exclusively for technical evaluation. They do not represent real legal, regulatory, or compliance requirements. The demo user identities are **assessment-only** and are not production authentication.

## Implemented Phases

### Phase 1 — Foundation & Synthetic Documents
- Independent project layout under `option-b-regulatory-docs/`.
- Centralized environment configuration (`app/config.py`, `.env.example`).
- Domain constants, exceptions, SHA-256 hashing (`app/core/`).
- Single centralized role permission policy (`app/core/permissions.py`):
  - `viewer` -> `public`
  - `analyst` -> `public`, `internal`
  - `compliance_officer` -> `public`, `internal`, `restricted`
- SQLAlchemy persistence foundation and 9 validated tables (`app/database/`, `app/models/`):
  `users`, `documents`, `document_sections`, `obligations`, `questions`, `answers`, `citations`, `ingestion_runs`, `audit_logs`.
- Pydantic schemas (`app/schemas/document.py`, `app/schemas/ingestion.py`).
- Deterministic synthetic document generator (`scripts/generate_documents.py`) producing `DOC-001` through `DOC-005` and `data/raw/documents/manifest.json`.
- Idempotent demo identity seeding script (`scripts/seed_users.py`).

### Phase 2 — Document Ingestion, Section Extraction & Exact Source Offsets
- **Repository layer** (`app/repositories/document_repository.py`) for documents, sections, and ingestion run persistence.
- **Deterministic section extractor** (`app/services/section_extractor.py`):
  - Reads unmodified UTF-8 text without newline conversion (`newline=""`).
  - Parses leading `KEY: VALUE` metadata header lines cleanly.
  - Supports arbitrary section counts and nested numbering (e.g., `1`, `1.1`, `1.1.1`, `2.3.4`).
  - Preserves document-level introductory text before the first `SECTION` heading as `<DOC-ID>:INTRO` instead of discarding it.
  - Rejects empty documents, missing numbered sections, duplicate section numbers, empty section bodies, and malformed all-caps `SECTION...` headings while allowing normal prose such as `"Section 1.2 describes..."`.
- **Exact source-offset convention:**
  - All offsets are **zero-based, half-open Python string ranges `[start_offset, end_offset)`** measured directly against the original unmodified decoded source text stored in `documents.raw_content`.
  - Both full section spans (`start_offset`, `end_offset`, `source_text`) and body-only spans (`body_start_offset`, `body_end_offset`, `body_text`) are stored on `document_sections`.
  - Guaranteed invariants:
    - `original_text[start_offset:end_offset] == source_text`
    - `original_text[body_start_offset:body_end_offset] == body_text`
- **Manifest-driven ingestion pipeline** (`app/services/ingestion_service.py`, `scripts/ingest_documents.py`):
  - Validates `manifest.json` structure, unique document IDs, entry schemas, safe relative file paths (no path traversal), file existence, SHA-256 content hashes, header metadata consistency, adversarial flag consistency, and section counts/refs.
  - Preserves adversarial content in `DOC-005` verbatim as untrusted source data.
  - Applies safe additive schema upgrades in `app/database/init_db.py` without dropping or recreating the database.
  - Tracks every attempt in `ingestion_runs` with `status` and `outcome` (`ingested`, `unchanged`, `source_changed`, `failed`).
  - Uses per-document transactions with automatic rollback on failure so failed runs never leave partially committed document or section rows.
- **Idempotency & source-change handling:**
  - Re-running ingestion against unchanged files detects matching SHA-256 hashes, avoids creating duplicate document or section records, and records `outcome="unchanged"`.
  - If an already-ingested `document_id` appears with a different SHA-256 hash, RegIntel **refuses to silently overwrite** the immutable stored revision or reassign existing section references. It records `status="failed"` / `outcome="source_changed"` with both old and incoming hashes and exits with status code `1`.

## Synthetic Document Catalogue

| Document ID | Title | Type | Access Level | Adversarial |
| --- | --- | --- | --- | --- |
| `DOC-001` | Fictional Financial Reporting Rules | `regulation` | `public` | No |
| `DOC-002` | Fictional Customer Data Protection Regulation | `regulation` | `public` | No |
| `DOC-003` | Internal Incident Response Policy | `internal_policy` | `internal` | No |
| `DOC-004` | Internal Access Management Policy | `internal_policy` | `internal` | No |
| `DOC-005` | Confidential Compliance Investigation Policy | `internal_policy` | `restricted` | Yes |

## Reproducing Phases 1 & 2 on Windows (PowerShell)

```powershell
cd D:\Projects\V-TEKI\Product_2\option-b-regulatory-docs
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\generate_documents.py
.\.venv\Scripts\python.exe -m app.database.init_db
.\.venv\Scripts\python.exe scripts\seed_users.py
.\.venv\Scripts\python.exe scripts\ingest_documents.py
.\.venv\Scripts\python.exe scripts\ingest_documents.py   # second run verifies idempotency
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short
```

Optional CLI flags for `scripts/ingest_documents.py`:
- `--manifest <path>` — alternate manifest path
- `--documents-dir <path>` — alternate source documents directory
- `--json` — output full structured `IngestionSummary` JSON

Execution evidence:
- Phase 1: `evidence/phase-01-results.txt`
- Phase 2: `evidence/phase-02-results.txt`
