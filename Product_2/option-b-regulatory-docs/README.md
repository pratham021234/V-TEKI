# RegIntel — Product 02

**Regulatory Obligation Intelligence & Grounded Question Answering Platform**

Part of the V-TEKI Enterprise Intelligence repository (`option-b-regulatory-docs/`).
RegIntel is an independent product built with Python 3.11+, FastAPI, SQLAlchemy, Pydantic, SQLite (with FTS5 support check), Streamlit, and Pytest. No external LLM API key, vector database, or Docker runtime is required.

> **Assessment Notice:** RegIntel is an assessment prototype for **synthetic fictional documents**. It is **not** a legal-advice engine, does **not** represent real legal or regulatory requirements, and does **not** certify regulatory compliance. Demo user identities are **assessment-only** and are not production authentication.

## Implemented Phases

### Phase 1 — Foundation & Synthetic Documents
- Independent project layout under `option-b-regulatory-docs/`.
- Centralized environment configuration (`app/config.py`, `.env.example`).
- Domain constants, exceptions, SHA-256 hashing (`app/core/`).
- Centralized role permission policy (`app/core/permissions.py`):
  - `viewer` -> `public`
  - `analyst` -> `public`, `internal`
  - `compliance_officer` -> `public`, `internal`, `restricted`
- SQLAlchemy persistence foundation and 9 validated tables (`users`, `documents`, `document_sections`, `obligations`, `questions`, `answers`, `citations`, `ingestion_runs`, `audit_logs`).
- Synthetic document generator (`scripts/generate_documents.py`) producing `DOC-001` through `DOC-005` and `data/raw/documents/manifest.json`.
- Idempotent demo identity seeding script (`scripts/seed_users.py`).

### Phase 2 — Document Ingestion, Section Extraction & Exact Source Offsets
- Repository layer (`app/repositories/document_repository.py`).
- Deterministic section extractor (`app/services/section_extractor.py`) reading unmodified UTF-8 text (`newline=""`), preserving introductory text as `<DOC-ID>:INTRO`, supporting nested numbering, and rejecting malformed headings/duplicates/empty bodies.
- Exact source-offset convention: **zero-based, half-open character ranges `[start_offset, end_offset)`** measured directly against original unmodified `documents.raw_content` (and independently verifiable against the disk `.txt` files).
- Manifest-driven transactional ingestion (`app/services/ingestion_service.py`, `scripts/ingest_documents.py`) with SHA-256 validation, idempotency, source-change protection (`source_changed`), path-traversal protection, and verbatim adversarial payload preservation.

### Phase 3 — Deterministic Obligation Extraction & Deadline Intelligence
- **Architecture:**
  1. `app/services/sentence_segmenter.py` — segments section body text into exact local spans without altering punctuation, Unicode, or whitespace, avoiding splits on decimals/abbreviations.
  2. `app/services/deadline_extractor.py` — extracts and classifies timing expressions (`response_deadline`, `minimum_retention`, `absolute_date`, `periodic_interval`, `duration`, `ambiguous`) while keeping `business_days`, `calendar_days`, and unqualified `days` distinct. Never converts relative durations into invented calendar dates, and marks ambiguous phrases (e.g., `"as soon as reasonably practicable"`) as `ambiguous` with `review_required=True` and `deadline_normalized=None`.
  3. `app/core/obligation_rules.py` — contextual normative classification and explainable deterministic confidence scoring.
  4. `app/schemas/obligation.py` — strict Pydantic schemas (`NormalizedDeadline`, `ExtractedStatement`, `DocumentExtractionResult`, `ExtractionRunOutput`, `ExtractionSummary`) enforcing invariants.
  5. `app/services/obligation_extractor.py` & `scripts/extract_obligations.py` — translates local spans to document-level `[start_offset, end_offset)` offsets, generates deterministic IDs (`STMT-...` and `OBL-...` with SHA-256 span digest), validates against original source text, and writes:
     - `data/processed/obligation_extraction.json`
     - `evidence/phase-03-extraction-summary.json`
- **Normative Classification Rules:**
  - `must` / `must only` / `shall` -> `requirement` (**included** in mandatory register if confidence >= 0.70)
  - `must not` / `shall not` / `must never` / `shall never` / `may not` -> `prohibition` (**included** in mandatory register if confidence >= 0.70)
  - `may` (permission context only; epistemic uses like `"may occur"` are excluded) -> `permission` (**excluded** from mandatory register)
  - `should` / `should not` / `encouraged to` -> `guidance` (**excluded** from mandatory register)
  - `expected to` / mixed mandatory + non-mandatory wording -> `uncertain` (**excluded**, flagged `review_required=True`)
  - Quoted meta-examples, cross-reference-only sentences, and adversarial imperative lines lacking normative markers (e.g., `DOC-005:1.4`) are **not** extracted as obligations.
- **Confidence Thresholds (Internal Heuristics Only):**
  - `0.90–1.00`: `high` (no automatic review unless another uncertainty exists)
  - `0.70–0.89`: `medium` (review triggered when ambiguous/mixed markers or unqualified `days` occur)
  - `< 0.70`: `low` (`review_required=True`; excluded from mandatory register)
  - Deductions apply transparently for conditional/exception clauses, compound negation, vague subjects, mixed markers, long clauses, multiple timing expressions, unqualified `days`, and ambiguous timing phrases.
- **Known Limitations:**
  - Rule-based extraction may miss implicit obligations expressed without standard modal verbs, or require human review on heavily nested legal cross-references and multi-clause sentences.
  - Phase 3 saves validated artifacts to JSON; persistence into the `obligations` table and review workflow belong to Phase 4.

## Synthetic Document Catalogue

| Document ID | Title | Type | Access Level | Adversarial |
| --- | --- | --- | --- | --- |
| `DOC-001` | Fictional Financial Reporting Rules | `regulation` | `public` | No |
| `DOC-002` | Fictional Customer Data Protection Regulation | `regulation` | `public` | No |
| `DOC-003` | Internal Incident Response Policy | `internal_policy` | `internal` | No |
| `DOC-004` | Internal Access Management Policy | `internal_policy` | `internal` | No |
| `DOC-005` | Confidential Compliance Investigation Policy | `internal_policy` | `restricted` | Yes |

## Reproducing Phases 1–3 on Windows (PowerShell)

```powershell
cd D:\Projects\V-TEKI\Product_2\option-b-regulatory-docs
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\generate_documents.py
.\.venv\Scripts\python.exe -m app.database.init_db
.\.venv\Scripts\python.exe scripts\seed_users.py
.\.venv\Scripts\python.exe scripts\ingest_documents.py
.\.venv\Scripts\python.exe scripts\extract_obligations.py
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short
```

Execution evidence:
- Phase 1: `evidence/phase-01-results.txt`
- Phase 2: `evidence/phase-02-results.txt`
- Phase 3: `evidence/phase-03-results.txt` and `evidence/phase-03-extraction-summary.json`
