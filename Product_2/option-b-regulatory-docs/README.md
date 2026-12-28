# RegIntel — Product 02

**Regulatory Obligation Intelligence & Grounded Question Answering Platform**

Part of the V-TEKI Enterprise Intelligence repository (`option-b-regulatory-docs/`).
RegIntel is an independent product built with Python 3.11+, FastAPI, SQLAlchemy, Pydantic, SQLite (with FTS5), Streamlit, and Pytest. No external LLM API key, vector database, or Docker runtime is required.

> **Assessment & Security Notice:** RegIntel is an assessment prototype for **synthetic fictional documents**. It is **not** a legal-advice engine and does **not** certify regulatory compliance. The `X-Demo-User-Id` identity selector is strictly for **local assessment demonstration** — it is **NOT** production authentication.

## Implemented Phases

- **Phase 1 — Foundation & Synthetic Documents:** project layout, config, centralized role policy (`app/core/permissions.py`), 9 SQLAlchemy tables, 5 synthetic documents (`DOC-001`–`DOC-005`), `manifest.json`, and 3 seeded demo users.
- **Phase 2 — Document Ingestion & Exact Source Offsets:** deterministic section extraction, SHA-256 verification, idempotent ingestion, source-change protection, and zero-based half-open `[start_offset, end_offset)` spans.
- **Phase 3 — Deterministic Obligation Extraction & Deadline Intelligence:** modal/contextual classification (`requirement`, `prohibition`, `permission`, `guidance`, `uncertain`), distinct deadline kinds, explainable confidence heuristics, and validated JSON output.
- **Phase 4 — Persistent Obligation Register & Review Workflow:** SQLite `obligations` table restricted to `requirement`/`prohibition`, idempotent sync preserving review decisions, `approve`/`reject`/`needs_clarification` workflow, query/filter service, and append-only audit trail.
- **Phase 5 — Role-Based Authorization & Secure Retrieval:** centralized backend identity resolution (`X-Demo-User-Id` → SQLite `users`), SQL-level `access_level IN (...)` filtering across documents/sections/obligations/FTS5 search, non-disclosing `404` denials, and sanitized audit logs.
- **Phase 6 — Grounded Question Answering & Citation Integrity:**
  - **Pipeline (`app/services/qa_service.py`):** `POST /api/v1/questions` → resolve backend identity → pre-filtered Phase 5 search → load authorized sections → deterministic evidence selection & sufficiency check (`evidence_selector.py`) → provider-independent `DeterministicAnswerGenerator` (`answer_generator.py`) → strict `GeneratedAnswerPayload` validation → 11-check `citation_validator.py` → atomic SQLite persistence (`questions`, `answers`, `citations`) → audit logging (`QUESTION_ASKED`, `QUESTION_ANSWERED`, `QUESTION_INSUFFICIENT_EVIDENCE`, `CITATION_VALIDATION_FAILED`).
  - **Citation Integrity Validator (`app/services/citation_validator.py`):** separates **source integrity** (doc exists, section exists, ownership, authorization, SHA-256 hash, non-negative/in-bounds `[start, end)`, exact `raw_content[start:end] == quoted_text`, span inside parent section) from **answer support** (lexical grounding confirming cited text substantively backs the claim).
  - **Insufficient-Evidence Policy:** returns `status="insufficient_evidence"`, `citations=[]`, and `confidence="low"` when authorized evidence is missing, unrelated, partial, conflicting, or contains unsupported factual concepts (e.g., penalty for missing deadline).
  - **Confidence Disclaimer:** answer confidence (`high`/`medium`/`low`) reflects internal evidence-support coverage only — NOT a probability of legal correctness.
  - **Access-Controlled History:** `GET /api/v1/questions` and `GET /api/v1/questions/{question_id}` restrict non-officer roles to their own records and hide any answer referencing unauthorized citations.
  - **Client Role Override Blocked:** `QuestionRequest` uses `extra="forbid"`, rejecting client-supplied `role` fields with `HTTP 422`.

## API Startup & Example Requests (Windows PowerShell)

```powershell
cd D:\Projects\V-TEKI\Product_2\option-b-regulatory-docs
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- Swagger UI: `http://127.0.0.1:8000/docs`
- Health: `http://127.0.0.1:8000/api/v1/health`

```powershell
# Ask a grounded question as Viewer
$body = '{"question": "What is the incident reporting deadline?"}'
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/questions" -Headers @{"X-Demo-User-Id"="USER-001"} -ContentType "application/json" -Body $body

# Ask an unsupported question (returns status="insufficient_evidence", citations=[])
$body = '{"question": "What is the exact penalty for missing the reporting deadline?"}'
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/questions" -Headers @{"X-Demo-User-Id"="USER-001"} -ContentType "application/json" -Body $body
```

## Full Reproduction Commands (Phases 1–6)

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
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short
```

Evidence files:
- Phase 1–5: `evidence/phase-01-results.txt` through `evidence/phase-05-results.txt`
- Phase 6: `evidence/phase-06-results.txt`, `evidence/phase-06-qa-results.json`, `evidence/phase-06-citation-validation.json`
