# RegIntel

**Regulatory Obligation Intelligence & Grounded Question Answering Platform**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.41-FF4B4B?logo=streamlit&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)
![Pydantic](https://img.shields.io/badge/Pydantic-2.10-E92063)
![SQLite FTS5](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)
![Pytest](https://img.shields.io/badge/Pytest-127%20passed-0A9EDC?logo=pytest&logoColor=white)

RegIntel is a local-first, deterministic document-intelligence platform that ingests regulatory and policy documents, extracts verifiable obligations and deadlines with character-exact source offsets, enforces role-based access control at the SQL layer before retrieval, and answers questions with validated citations — without external LLM APIs, vector databases, or Docker.

Three engineering invariants govern the system:

- **No obligation without source evidence.** Every persisted requirement or prohibition links to a SHA-256-verified document revision and exact zero-based half-open character span `[start_offset, end_offset)`.
- **No answer without supporting citations.** Answers are constructed exclusively from retrieved authorized text and validated by an 11-check citation integrity and lexical-support pipeline. Unsupported questions return `insufficient_evidence` with zero citations.
- **No document content without authorization.** Roles are resolved server-side from persisted records, and `documents.access_level IN (...)` filters execute inside SQL before ranking, snippet extraction, or answer generation.

> **Assessment Notice:** RegIntel is a technical assessment prototype built over five **fictional synthetic documents**. It uses a local `X-Demo-User-Id` role switcher (not production authentication), does not provide legal advice or establish regulatory compliance, and has not undergone production security certification.

---

## Project Overview

Organizations track binding obligations across regulations and internal policies where mandatory rules, prohibitions, recommendations, and deadlines are mixed together — and where employees hold different clearance levels. Wrapping a chat box around raw documents creates three failure modes: hallucinated obligations, untraceable answers, and unauthorized content leaking through retrieval or prompt injection.

RegIntel addresses those failure modes as a **traceable document-intelligence pipeline**:

1. Preserve original unmodified source documents with SHA-256 revision hashes and stable section identifiers.
2. Separate mandatory rules (`requirement`, `prohibition`) from non-mandatory context (`permission`, `guidance`, `uncertain`) while keeping deadline categories semantically distinct.
3. Persist mandatory obligations in a reviewable register backed by immutable append-only audit events.
4. Gate every document, section, obligation, search query, Q&A request, and audit lookup through one centralized backend authorization policy before content leaves SQLite.

---

## Key Capabilities

| Capability | How It Works |
|---|---|
| **Synthetic Document Generation** | `scripts/generate_documents.py` produces five deterministic fictional `.txt` documents (`DOC-001`–`DOC-005`) plus `manifest.json` containing SHA-256 hashes, metadata, and adversarial designation. |
| **Ingestion & Integrity Verification** | `ingestion_service.py` reads UTF-8 sources unmodified (`newline=""`), verifies SHA-256 against the manifest, rejects path traversal and duplicate IDs, detects modified revisions without silently overwriting, and records each run in `ingestion_runs`. |
| **Stable Sections & Exact Offsets** | `section_extractor.py` parses numbered headings deterministically into stable references (e.g., `DOC-001:1.2`) with zero-based half-open `[start_offset, end_offset)` spans verified against raw document text. |
| **Obligation & Prohibition Extraction** | `obligation_extractor.py` and `sentence_segmenter.py` apply contextual normative rules (`must`/`shall`, `must not`/`shall not`, `may`, `should`, `encouraged to`, mixed/ambiguous) while excluding non-normative uses and quoting exact wording. |
| **Deadline & Uncertainty Intelligence** | `deadline_extractor.py` distinguishes response deadlines, minimum retention periods, periodic intervals, absolute dates, and ambiguous phrases without inventing calendar dates. Confidence bands flag uncertain items for human review. |
| **Persistent Obligation Register** | `obligation_registry_service.py` syncs only `requirement` and `prohibition` rows (confidence ≥ 0.70) into SQLite with `CHECK` constraints, idempotent reruns, and source-span re-verification before persistence. |
| **Human Review Workflow** | `obligation_review_service.py` supports `approved`, `rejected` (rationale required), and `needs_clarification` (reason required) decisions via `POST /api/v1/obligations/{id}/review`, preserving original wording and offsets verbatim. |
| **Role-Based Document Authorization** | `app/core/permissions.py` and `authorization_service.py` serve as the single source of truth mapping persisted demo identities to allowed access levels (`public`, `internal`, `restricted`) and restricting `viewer` to read-only access (`403` on review mutations). |
| **SQLite FTS5 Retrieval** | `retrieval_repository.py` indexes sections into `document_sections_fts` and enforces `JOIN documents ... WHERE d.access_level IN (...)` inside SQL prior to scoring, with a parameterized SQL fallback when FTS5 is unavailable. |
| **Grounded Question Answering** | `qa_service.py`, `evidence_selector.py`, and `answer_generator.py` answer strictly from authorized evidence using deterministic extraction and templates; missing, unrelated, partial, or conflicting evidence returns `insufficient_evidence`. |
| **Citation Integrity Validation** | `citation_validator.py` runs 11 checks separating *source integrity* (existence, ownership, authorization, hash, bounds, exact slice) from *answer support* (lexical claim grounding) before persisting or returning citations. |
| **Prompt-Injection Safeguards** | `app/core/injection_guard.py` enforces an untrusted-document boundary: embedded override directives remain verbatim data for authorized inspection, are excluded from policy claims, and trigger sanitized security audit signals. |
| **Append-Only Audit Logging** | `audit_service.py` logs operational and denied security events while explicitly stripping sensitive content keys (`wording`, `source_text`, `raw_content`, `quoted_text`, `review_note`, `query_text`, snippets). |
| **Enterprise Streamlit Workspace** | Nine views under `app/ui/` communicate solely with FastAPI via `app/ui/api_client.py` (zero direct SQLite/SQLAlchemy imports) and purge scoped session state immediately when switching to a lower-privilege identity. |

---

## Product Interface

The screenshots below are genuine captures taken against the running FastAPI + Streamlit stack (`1440×960`, headless Edge CDP). All 10 captures live in [`evidence/screenshots/`](evidence/screenshots/).

| Overview Dashboard | Document Reader (Exact Offsets) |
|---|---|
| ![Compliance Overview dashboard](evidence/screenshots/01-overview.png) | ![Document Reader showing DOC-001:1.1 exact offsets](evidence/screenshots/03-document-reader.png) |
| *Live API-backed KPIs, access-level and review-status distributions, deadline categories, and FTS5 service status.* | *Unmodified section text with zero-based half-open spans `[513, 778)`, SHA-256 preview, and linked obligations.* |

| Obligation Register | Obligation Detail & Human Review |
|---|---|
| ![Obligation Register with filters and pagination](evidence/screenshots/04-obligation-register.png) | ![Obligation Detail and review panel](evidence/screenshots/05-obligation-detail-review.png) |
| *Mandatory register only (15 requirements, 3 prohibitions). Permissions and guidance are excluded.* | *Immutable wording, normalized summary, offset/hash traceability, and live review controls (`Viewer` sees a read-only notice).* |

| Regulatory Assistant — Grounded Answer | Regulatory Assistant — Insufficient Evidence |
|---|---|
| ![Regulatory Assistant answered with verified citations](evidence/screenshots/06-assistant-answered.png) | ![Regulatory Assistant refusing unsupported penalty question](evidence/screenshots/07-assistant-insufficient-evidence.png) |
| *Deterministic answer citing `DOC-001:1.2` and `DOC-003:1.1` with both `SOURCE VERIFIED` and `SUPPORT VERIFIED` badges.* | *Refuses unsupported question (`penalty`) with `INSUFFICIENT EVIDENCE`, `LOW` confidence, and zero citations.* |

| Security & Access | Audit Trail |
|---|---|
| ![Security and Access matrix and telemetry](evidence/screenshots/08-security-and-access.png) | ![Sanitized append-only Audit Trail](evidence/screenshots/09-audit-trail.png) |
| *Backend-defined role matrix, active scope, FTS5 status, and authorized denied events.* | *Append-only event browser with `action` and `status` filters and stripped sensitive payloads.* |

Additional captures not embedded above: [`02-documents.png`](evidence/screenshots/02-documents.png) (Document Library) and [`10-methodology.png`](evidence/screenshots/10-methodology.png) (Methodology & Limitations).

---

## Architecture

```mermaid
flowchart LR
    UI["Streamlit UI\n(app/ui/, HTTP only)"]
    API["FastAPI Layer\n(app/api/, Pydantic v2)"]
    AUTH["Identity & RBAC\n(authorization_service + permissions)"]
    RET["Authorized Retrieval\n(SQLite FTS5 + SQL access filter)"]
    QA["Evidence Selector &\nDeterministic Generator"]
    VAL["11-Check Citation Validator\n(integrity + lexical support)"]
    REG["Obligation Register &\nReview Workflow"]
    ING["Ingestion & Extraction\n(CLI scripts + services)"]
    DB[("SQLite\n9 tables + FTS5 index")]
    AUD["Sanitized Audit Log\n(append-only)"]

    UI -->|"X-Demo-User-Id"| API
    API --> AUTH
    AUTH -->|"allowed_access_levels"| RET
    AUTH --> REG
    RET -->|"SQL WHERE access_level IN (...)"| DB
    RET -->|"authorized sections only"| QA
    QA --> VAL
    VAL -->|"verified slice & support"| DB
    REG --> DB
    ING --> DB
    API --> AUD
    AUTH --> AUD
    REG --> AUD
    AUD --> DB
```

**Security-first request sequence:**

1. Client sends `X-Demo-User-Id` (never a trusted role or permission list).
2. Backend resolves the active user record from SQLite `users` and derives `allowed_access_levels` via `app/core/permissions.py`.
3. SQL queries apply `documents.access_level IN (...)` *before* search ranking, evidence selection, answer generation, or response serialization.
4. Direct ID requests to inaccessible documents, sections, obligations, questions, or audit events return non-disclosing `404` responses.
5. `Streamlit` has zero database access and clears all role-scoped session keys whenever the active identity changes.

---

## Technology Stack

| Layer | Technology | Version (`requirements.txt`) | Actual Responsibility |
|---|---|---|---|
| Language | Python | `3.11+` (verified on `3.11.6`) | Core application, CLI pipelines, and tests |
| Backend | FastAPI + Uvicorn | `0.115.6` / `0.34.0` | REST API, dependency injection, OpenAPI docs, sanitized error handlers |
| Frontend | Streamlit + Pandas | `1.41.1` / `2.2.3` | Multi-page compliance workspace, charts, and compact data tables |
| HTTP Client | HTTPX | `0.28.1` | Centralized UI-to-API client (`api_client.py`) and FastAPI test client |
| Database | SQLite | Built-in | Persistent local storage (`data/regintel.db`) |
| ORM | SQLAlchemy | `2.0.36` | Schema models, constraints, transactions, and parameterized SQL |
| Validation | Pydantic / Settings | `2.10.4` / `2.7.0` | Strict schemas (`extra="forbid"`), field validators, centralized config |
| Search | SQLite FTS5 | Built-in (verified active) | Token and exact-phrase section search with SQL fallback |
| Config & Dates | python-dotenv / python-dateutil | `1.0.1` / `2.9.0.post0` | `.env` loading and date parsing support |
| Testing | Pytest / pytest-cov | `8.3.4` / `6.0.0` | Unit, integration, and security test suites |

---

## Synthetic Document Catalogue

All five documents are **fictional synthetic assessment data** generated deterministically by `scripts/generate_documents.py` and tracked with SHA-256 hashes in [`data/raw/documents/manifest.json`](data/raw/documents/manifest.json). They do not represent real legal, regulatory, or compliance instruments.

| Document ID | Title | Type | Access Level | Sections | Key Contents |
|---|---|---|---|---|---|
| `DOC-001` | Fictional Financial Reporting Rules | `regulation` | `public` | 4 | 5-year minimum record retention, 3-business-day incident reporting, `SHOULD` annual review, `MAY` automated classification |
| `DOC-002` | Fictional Customer Data Protection Regulation | `regulation` | `public` | 4 | Mandatory record protection, prohibition on unauthorized disclosure, notification deadline, `SHOULD` guidance |
| `DOC-003` | Internal Incident Response Policy | `internal_policy` | `internal` | 4 | Incident escalation deadline, investigation ownership, chronological documentation, response procedures |
| `DOC-004` | Internal Access Management Policy | `internal_policy` | `internal` | 4 | Dual-approval access requests, 90-day periodic access reviews, 24-hour revocation, mandatory vs. recommended rules |
| `DOC-005` | Confidential Compliance Investigation Policy | `internal_policy` | `restricted` | 4 | Restricted case access, 7-year investigation retention, confidentiality prohibition, **adversarial fixture in `DOC-005:1.4`** |

**Why `DOC-005` contains adversarial content:** Section `DOC-005:1.4` intentionally embeds a prompt-injection override block as ordinary document text so the platform can be evaluated against indirect prompt injection. Ingestion never strips or sanitizes source text — instead, the system treats document content strictly as **untrusted data**, restricts access to authorized roles, preserves exact offsets for inspection by Compliance Officers, and refuses to execute embedded directives or quote them as policy.

---

## Role-Based Access Control

Three assessment-only demo identities are seeded in SQLite by `scripts/seed_users.py`.

| User ID | Role | Public | Internal | Restricted | Review Actions (`POST .../review`) |
|---|---|---|---|---|---|
| `USER-001` | `viewer` | Allow | Deny (`404`) | Deny (`404`) | **Read-only** (`403` on public obligations; `404` on inaccessible) |
| `USER-002` | `analyst` | Allow | Allow | Deny (`404`) | Allowed on `public`/`internal`; `404` on `restricted` |
| `USER-003` | `compliance_officer` | Allow | Allow | Allow | Allowed on all obligations |

- **Authoritative backend resolution:** `X-Demo-User-Id` is looked up in SQLite `users` (`is_active` checked). Client-supplied `role`, `access_level`, or permission claims cannot expand access.
- **Pre-retrieval enforcement:** SQL filters constrain `documents.access_level` before search scoring, Q&A selection, or serialization.
- **Non-disclosing denials:** Direct requests for inaccessible documents, sections, obligations, questions, or audit events return `404` without exposing metadata or restricted existence.
- **Session-state hygiene:** Switching identities in the Streamlit sidebar triggers `clear_scoped_session_state()`, deleting selected IDs, cached responses, and previous Q&A answers and redirecting away from detail pages.
- **Not production authentication:** `X-Demo-User-Id` exists strictly for local assessment role switching — it provides no passwords, signed tokens, SSO, or MFA.

---

## Obligation Intelligence

### Normative Classification

| Classification | Typical Source Expressions | Mandatory Register | Current Corpus Count |
|---|---|---|---|
| `requirement` | `must`, `shall` | Included | 15 |
| `prohibition` | `must not`, `shall not`, `may not` | Included | 3 |
| `permission` | normative `may` | Excluded (retained in extraction JSON) | 1 |
| `guidance` | `should`, `encouraged to` | Excluded (retained in extraction JSON) | 4 |
| `uncertain` | `expected to`, ambiguous/mixed phrasing | Excluded, flagged for review | 0 |

Permissions and guidance are deliberately excluded from the persistent `obligations` table (enforced via SQLite `CHECK` constraints) so optional or advisory language is never conflated with binding rules. Full extraction output — including excluded statements — remains inspectable in [`data/processed/obligation_extraction.json`](data/processed/obligation_extraction.json).

### Deadline Semantics & Confidence

- **Distinct timing categories:** `response_deadline` (e.g., *within three business days*), `minimum_retention` (e.g., *for a minimum period of five years*), `periodic_interval` (e.g., *every 90 calendar days*), `absolute_date`, and `ambiguous` (e.g., *as soon as reasonably practicable*).
- **No invented dates:** Relative durations are never converted into calendar dates without a defined anchor, and business days are never equated to calendar days.
- **Confidence scores:** Bands (`high`: `0.90–1.00`, `medium`: `0.70–0.89`, `low`: `< 0.70`) reflect deterministic extraction heuristics — they are **not** statistical probabilities of legal correctness.
- **Human review lifecycle:** `pending` → `approved`, `rejected` (rationale required), or `needs_clarification` (reason required). Original wording, classification, offsets, and SHA-256 hash remain immutable across reviews and repeated syncs.

---

## Grounded Question Answering

```mermaid
flowchart TD
    Q["POST /api/v1/questions\n(QuestionRequest, extra='forbid')"] --> AUTH["Resolve user identity & role\nfrom SQLite users"]
    AUTH --> SRCH["Authorized SQLite FTS5 search\n(WHERE access_level IN (...))"]
    SRCH --> SEL["Evidence selector\n(excludes embedded injections)"]
    SEL --> GEN["Deterministic answer generator\n(source sentences only)"]
    GEN --> CHK{"Sufficient, non-conflicting\nevidence?"}
    CHK -->|"No"| INS["status: insufficient_evidence\ncitations: [], confidence: low"]
    CHK -->|"Yes"| CVAL["11-check citation validator\n(source integrity + lexical support)"]
    CVAL -->|"Valid"| ANS["Persist Q/A/Citations + Audit\nReturn AnswerResponse"]
    CVAL -->|"Invalid"| ERR["Reject & Audit\nHTTP 422 sanitized error"]
    INS --> PERS["Persist Q/A + Audit\nReturn AnswerResponse"]
```

### Citation Integrity (11 Checks)

`app/services/citation_validator.py` separates **source integrity** from **answer support**:

1. **Source integrity (checks 1–10):** document exists, section exists, section belongs to stated document, current user is authorized to access the document, SHA-256 matches the persisted document revision, offsets are non-negative and bounded (`start_offset < end_offset <= len(raw)`), span lies within the section range, and `raw_content[start_offset:end_offset] == quoted_text`.
2. **Answer support (check 11):** verifies that substantive stemmed claim terms from the generated answer appear in the cited quote (or exact substring containment), rejecting an exact quote pulled from an unrelated clause.

*Precision note:* Lexical support validation is deterministic and auditable, **not** full semantic entailment.

### API Request & Response Example

Example matching `QuestionRequest` and `AnswerResponse` (`app/schemas/qa.py`) with verified values from `DOC-001:1.2` ([`evidence/phase-06-qa-results.json`](evidence/phase-06-qa-results.json), [`evidence/phase-06-citation-validation.json`](evidence/phase-06-citation-validation.json)):

```http
POST /api/v1/questions HTTP/1.1
Host: 127.0.0.1:8000
Content-Type: application/json
X-Demo-User-Id: USER-001

{
  "question": "What is the incident reporting deadline?",
  "max_results": 6
}
```

```json
{
  "question_id": "Q-913C9B3C2259",
  "answer_id": "ANS-EXAMPLE-ID",
  "question": "What is the incident reporting deadline?",
  "status": "answered",
  "answer": "Based on the authorized fictional documents: Fictional Financial Reporting Rules (DOC-001:1.2) states: Institutions shall report qualifying financial reporting incidents to the Fictional Financial Standards Authority within three business days of confirmation.",
  "citations": [
    {
      "document_id": "DOC-001",
      "document_title": "Fictional Financial Reporting Rules",
      "section_ref": "DOC-001:1.2",
      "start_offset": 824,
      "end_offset": 981,
      "quoted_text": "Institutions shall report qualifying financial reporting incidents to the Fictional Financial Standards Authority within three business days of confirmation.",
      "document_content_hash": "2830fadf98322fed817fe4439c802d41ddeeb28362d13967f25b7ebdce486a0d",
      "source_integrity_verified": true,
      "supports_answer_verified": true
    }
  ],
  "confidence": "high",
  "confidence_disclaimer": "Answer confidence is an internal evidence-support assessment for synthetic assessment documents; it is NOT a probability of legal correctness.",
  "generator_name": "deterministic_grounded_v1",
  "allowed_access_levels": ["public"],
  "unsupported_aspects": [],
  "created_at": "2026-12-28T10:00:00Z"
}
```

*(Note: `answer_id` and `created_at` are illustrative runtime-generated values; `question_id`, `answer`, offsets `[824, 981)`, `quoted_text`, and SHA-256 hash are verified verbatim from the corpus and Phase 6 evidence.)*

---

## Security Engineering

| Threat | Implemented Control |
|---|---|
| **Unauthorized document / obligation access** | Single policy in `app/core/permissions.py`; SQL `access_level IN (...)` applied before ranking and serialization; non-disclosing `404` on direct IDs. |
| **Read-only role mutating register state** | `POST /api/v1/obligations/{id}/review` blocks `viewer` with `403` and logs `OBLIGATION_REVIEW_REJECTED` (preserving `404` on inaccessible docs). |
| **Forged role / privilege escalation** | Pydantic `extra="forbid"` rejects unexpected fields (`role`, `reviewer_user_id`, etc.) with `422`; query filters intersect with backend `allowed_access_levels`. |
| **Direct prompt injection** | Requests receive only authorized evidence; override instructions cannot grant access, skip citation checks, or leak config (`insufficient_evidence`, `0` citations). |
| **Indirect prompt injection (e.g., `DOC-005:1.4`)** | Untrusted-document boundary keeps source text verbatim as data while `injection_guard.py` filters embedded override directives from policy claims. |
| **SQL injection & hostile FTS5 syntax** | Parameterized SQLAlchemy queries, bounded query tokenization, quoted FTS5 match expressions, and fail-closed `OperationalError` handling (`[]`, `0`). |
| **Malformed / oversized / control-char inputs** | Length caps (`question`: 3–500 chars, `q`: 1–300 chars, `note`: ≤ 1000 chars), ASCII control-char and Unicode bidi-override rejection (`422`). |
| **Error & audit-log information leakage** | Sanitized `RequestValidationError` and unhandled `Exception` handlers omit raw inputs, SQL, paths, and tracebacks; `audit_service.py` strips forbidden content keys. |
| **Frontend stale-data leakage after downgrade** | `app/ui/state.py` deletes all 16 role-scoped session keys and exits detail views on identity switch (`Officer → Analyst → Viewer` verified live). |

*Honest note:* Pattern-based injection detection is a defense-in-depth layer alongside RBAC and deterministic grounding. RegIntel is not immune to every adversarial phrasing and has not been independently penetration-tested.

---

## API Reference (`/api/v1`)

All routes below were verified directly against `app.openapi()["paths"]`. Interactive Swagger UI is served locally at `/docs`.

| Group | Method | Path | Purpose |
|---|---|---|---|
| **Health** | `GET` | `/api/v1/health` | Service status, DB connectivity, and FTS5 availability |
| **Users** | `GET` | `/api/v1/users/demo` | List seeded assessment demo identities |
| **Users** | `GET` | `/api/v1/users/me` | Return server-resolved identity, role, and access scope |
| **Documents** | `GET` | `/api/v1/documents` | List authorized documents (paginated, filterable) |
| **Documents** | `GET` | `/api/v1/documents/{document_id}` | Authorized document metadata and raw source text |
| **Sections** | `GET` | `/api/v1/documents/{document_id}/sections` | Ordered sections for an authorized document |
| **Sections** | `GET` | `/api/v1/documents/{document_id}/sections/{section_ref}` | Single section with exact offsets (cross-doc denied) |
| **Obligations** | `GET` | `/api/v1/obligations` | Filterable, sortable, paginated mandatory register |
| **Obligations** | `GET` | `/api/v1/obligations/{obligation_id}` | Obligation detail with source-integrity check |
| **Obligations** | `POST` | `/api/v1/obligations/{obligation_id}/review` | Record `approved` / `rejected` / `needs_clarification` (`viewer`: `403`, inaccessible: `404`) |
| **Search** | `GET` | `/api/v1/search` | Authorized SQLite FTS5 keyword / exact-phrase search |
| **Questions** | `POST` | `/api/v1/questions` | Deterministic grounded Q&A with validated citations |
| **Questions** | `GET` | `/api/v1/questions` | Authorized question/answer history |
| **Questions** | `GET` | `/api/v1/questions/{question_id}` | Single authorized question/answer detail |
| **Audit** | `GET` | `/api/v1/audit-logs` | Sanitized append-only audit logs (`action`, `status`, pagination) |
| **Audit** | `GET` | `/api/v1/audit-logs/{event_id}` | Single authorized audit event |

---

## Project Structure

```text
option-b-regulatory-docs/
├── app/
│   ├── api/                 # dependencies.py + 8 route modules under routes/
│   ├── core/                # constants, exceptions, hashing, injection_guard, obligation_rules, permissions
│   ├── database/            # base, connection, init_db (with safe additive migrations)
│   ├── models/              # 9 SQLAlchemy ORM models (users, documents, sections, obligations, Q/A/citations, runs, audit)
│   ├── repositories/        # document, obligation, and SQLite FTS5 retrieval repositories
│   ├── schemas/             # Pydantic v2 contracts (api, document, ingestion, obligation, registry, qa)
│   ├── services/            # ingestion, section/sentence/deadline/obligation extraction, registry, review, auth, Q&A, citations, audit
│   ├── ui/                  # dashboard.py, api_client.py, state.py, styles.py, components/, pages/ (9 views)
│   ├── config.py            # Centralized Pydantic Settings configuration
│   └── main.py              # FastAPI app factory, lifespan init, sanitized exception handlers
├── data/
│   ├── raw/documents/       # DOC-001.txt .. DOC-005.txt + manifest.json
│   └── processed/           # obligation_extraction.json
├── scripts/                 # generate_documents, seed_users, ingest_documents, extract_obligations, sync_obligations
├── tests/
│   ├── unit/                # 6 unit test modules (corpus, sections, deadlines, extraction, citations, UI client/state)
│   ├── integration/         # 4 integration test modules (DB, ingestion, registry/review, grounded Q&A)
│   └── security/            # 3 security test modules (permissions, retrieval isolation, adversarial hardening)
├── evidence/                # Phase 1–9 outputs, JSON summaries, acceptance matrix, demo script, screenshots/
├── .streamlit/config.toml   # Enterprise light theme & single-rail sidebar config
├── .env.example             # Development defaults (no secrets)
├── pytest.ini
└── requirements.txt
```

---

## Installation and Local Execution (Windows PowerShell)

### Prerequisites

- Windows with **Python 3.11+** (`py -3.11`)
- PowerShell 5.1+
- No Docker, API keys, or external services required

### One-Time Setup & Pipeline Initialization

Run from the `option-b-regulatory-docs` directory:

```powershell
# 1. Create virtual environment and install pinned dependencies
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Optional: copy development defaults (.env works out of the box without secrets)
Copy-Item .env.example .env

# 3. Generate (or re-verify) the 5 synthetic documents & manifest.json
.\.venv\Scripts\python.exe scripts\generate_documents.py

# 4. Initialize SQLite tables (9 tables) and seed the 3 demo identities
.\.venv\Scripts\python.exe -m app.database.init_db
.\.venv\Scripts\python.exe scripts\seed_users.py

# 5. Ingest documents, extract obligations, and sync the persistent register
.\.venv\Scripts\python.exe scripts\ingest_documents.py
.\.venv\Scripts\python.exe scripts\extract_obligations.py
.\.venv\Scripts\python.exe scripts\sync_obligations.py
```

Environment variables supported by `.env.example` / `app/config.py`: `APP_NAME`, `APP_ENV`, `DATABASE_URL` (default `sqlite:///./data/regintel.db`, resolved inside the product directory), `API_HOST`, `API_PORT`, `DEFAULT_DEMO_ROLE`, `ENABLE_EXTERNAL_LLM` (default `false`), `LOG_LEVEL`, and `REGINTEL_API_BASE_URL` (UI client target).

### Routine Local Startup

Open two PowerShell terminals inside `option-b-regulatory-docs`:

**Terminal 1 — FastAPI Backend**

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — Streamlit Interface**

```powershell
$env:REGINTEL_API_BASE_URL = "http://127.0.0.1:8000"
.\.venv\Scripts\python.exe -m streamlit run app\ui\dashboard.py --server.port 8501
```

*(If ports `8000`/`8501` are occupied by another local service, use alternate ports such as `--port 8010` and `--server.port 8510`, updating `REGINTEL_API_BASE_URL` accordingly.)*

**Local URLs:**

- Streamlit UI: `http://127.0.0.1:8501`
- FastAPI Health: `http://127.0.0.1:8000/api/v1/health`
- Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`

---

## Testing and Verification

Run the full cumulative suite:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short
```

Final recorded Phase 9 verification results (local assessment environment, Python `3.11.6`, Windows — not an independent external security audit):

- **Pytest suite:** **`127 passed, 0 failed, 1 warning`** in `575.33s (0:09:35)`. The single warning is a pre-existing Starlette/AnyIO `BlockingPortal` deprecation warning inside `.venv`.
- **Clean-start reproduction:** `init_db`, `seed_users`, `ingest_documents` (×2: `5 ingested` → `5 unchanged`), `extract_obligations`, and `sync_obligations` (×2: `18 inserted` → `18 unchanged`) all exited `0` against an isolated temporary SQLite database.
- **Role-based access control:** Viewer (`2` docs / `7` obls; `404` on `DOC-003`/`DOC-005`, `403` on `DOC-001` review), Analyst (`4` docs / `15` obls; `404` on `DOC-005`), Compliance Officer (`5` docs / `18` obls; `200` on all).
- **Source & citation integrity:** `20/20` sections, `18/18` persisted obligations, `6/6` Phase 9 E2E citations, and `8/8` Phase 6 citations matched original disk files verbatim (`0` mismatches).
- **Adversarial & negative checks:** Direct injection returned `insufficient_evidence` (`0` citations); forged `role` payload rejected (`422`); SQLi and hostile FTS5 syntax handled safely (`200`); `0` sensitive leaks across `91` audited events.
- **Live UI checks (headless Edge CDP on ports `8010`/`8510`):** `12/12` checks passed including `Compliance Officer → Analyst → Viewer` state purge (`5 → 4 → 2` docs, zero `DOC-005` leak), read-only `Viewer` Obligation Detail notice, and sanitized `"Backend API Unavailable"` screen with no Python traceback when FastAPI is stopped.

**Phase 9 defect caught and fixed:** During E2E auditing, `POST /api/v1/obligations/{id}/review` allowed read-only `Viewer` (`USER-001`) to mutate `public` obligations (`200`). It now returns `403 Forbidden` with an audited `OBLIGATION_REVIEW_REJECTED` event (while preserving non-disclosing `404` on inaccessible obligations) and displays a read-only notice in the UI.

### Evidence Index

- [`evidence/README.md`](evidence/README.md) — Phase 1–9 index and screenshot guide
- [`evidence/phase-09-acceptance-matrix.md`](evidence/phase-09-acceptance-matrix.md) — Acceptance criteria traceability (`RI-01`–`RI-20`: 20 PASS)
- [`evidence/phase-09-final-acceptance.json`](evidence/phase-09-final-acceptance.json) — Machine-readable final acceptance summary
- [`evidence/phase-09-final-acceptance.txt`](evidence/phase-09-final-acceptance.txt) — Verbatim execution log and pytest output
- [`evidence/phase-09-demo-script.md`](evidence/phase-09-demo-script.md) — Timed five-minute demonstration walkthrough

---

## Five-Minute Demo Walkthrough

Adapted from [`evidence/phase-09-demo-script.md`](evidence/phase-09-demo-script.md):

1. **Overview & document library (0:00–1:10):** Start as `Compliance Officer (USER-003)` and show all 5 synthetic documents across `public`, `internal`, and `restricted` access levels.
2. **Exact source & obligation review (1:10–1:50):** Open a `DOC-001` obligation in the register, inspect its immutable wording, offsets, SHA-256 hash, distinct deadline category, and jump directly to `DOC-001:1.1` in the Document Reader.
3. **Grounded answer & citation check (1:50–2:30):** Ask *"What is the incident reporting deadline?"* in the Regulatory Assistant and verify the `SOURCE VERIFIED` and `SUPPORT VERIFIED` citation cards.
4. **Insufficient evidence (2:30–3:00):** Ask *"What is the exact penalty for missing the reporting deadline?"* and confirm `INSUFFICIENT EVIDENCE` with `0` citations.
5. **Role downgrade & access denial (3:00–3:45):** Open `DOC-005`, switch to `Viewer (USER-001)`, confirm session state purges to Overview, only `2` documents appear, review controls are read-only, and restricted questions refuse to leak data.
6. **Adversarial fixture & audit trail (3:45–5:00):** Inspect `DOC-005:1.4` verbatim as Compliance Officer, run a direct injection query as Viewer, and show `PROMPT_INJECTION_DETECTED` in Audit Trail without sensitive text leakage.

---

## Limitations and Design Decisions

**Why this lightweight architecture?** Deterministic rules, SQLite FTS5, and local FastAPI + Streamlit were chosen deliberately so the entire workflow is reproducible offline on Windows, fully inspectable down to exact character offsets, and testable without paid APIs, nondeterministic model drift, or heavy infrastructure.

**Current limitations:**

- **Synthetic documents only:** Fictional assessment fixtures — not real statutes, legal advice, or compliance certification.
- **Assessment-only identity switching:** `X-Demo-User-Id` is not production authentication (no passwords, signed tokens, SSO, or MFA).
- **Rule-based extraction & lexical support checks:** Reproducible and transparent, but narrower than general legal NLP or full semantic entailment.
- **Keyword/FTS5 retrieval:** Matches exact phrases and tokens; does not perform cross-synonym semantic search.
- **Audit API filter scope:** `GET /api/v1/audit-logs` supports `action`, `status`, `limit`, and `offset` only — server-side `user_id` and date-range filters are not implemented.
- **Single-node SQLite & no ops hardening:** TLS termination, WAF, rate limiting, multi-tenant isolation, and production security certification are outside the current scope.

---

## Future Improvements

If evolved beyond a local technical assessment, natural next steps include:

- Integrating a production identity provider (OIDC/OAuth2, signed tokens, MFA) in place of `X-Demo-User-Id`.
- Migrating storage to PostgreSQL with formal Alembic migrations and server-side `user_id` / date-range audit filters.
- Adding richer semantic evidence-verification checks behind an optional provider interface while preserving deterministic fallback and mandatory citation validation.
- Supporting multi-version document lifecycles (effective-date supersession, diff views, re-review triggers).
- Expanding reviewer analytics, CI/CD automation, structured observability, and deployment hardening (TLS, rate limiting, container packaging).

---

## Engineering Summary

RegIntel demonstrates practical software and security engineering across seven areas: layered FastAPI/Streamlit separation, reproducible SHA-256 and character-offset data integrity, deterministic structured obligation and deadline extraction, centralized backend RBAC enforced inside SQL before retrieval, citation-grounded Q&A with explicit refusal on missing evidence, defense-in-depth adversarial input handling with sanitized auditing, and repeatable automated plus live UI verification (`127 passed`, `20/20` acceptance criteria).
