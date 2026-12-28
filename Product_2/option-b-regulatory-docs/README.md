# RegIntel — Product 02

**Regulatory Obligation Intelligence & Grounded Question Answering Platform**

Part of the V-TEKI Enterprise Intelligence repository (`option-b-regulatory-docs/`).
RegIntel is an independent product built with Python 3.11+, FastAPI, SQLAlchemy, Pydantic, SQLite (with FTS5 support check), Streamlit, and Pytest. No external LLM API key, vector database, or Docker runtime is required.

> **Assessment Notice:** All generated documents are **synthetic assessment data** created exclusively for technical evaluation. They do not represent real legal, regulatory, or compliance requirements. The demo user identities are **assessment-only** and are not production authentication.

## Phase 1 Foundation Status

Implemented in Phase 1:

- Independent project layout under `option-b-regulatory-docs/`.
- Centralized environment configuration (`app/config.py`, `.env.example`).
- Domain constants, exceptions, SHA-256 hashing (`app/core/`).
- Single centralized role permission policy (`app/core/permissions.py`):
  - `viewer` -> `public`
  - `analyst` -> `public`, `internal`
  - `compliance_officer` -> `public`, `internal`, `restricted`
- SQLAlchemy persistence foundation and 9 validated tables (`app/database/`, `app/models/`):
  `users`, `documents`, `document_sections`, `obligations`, `questions`, `answers`, `citations`, `ingestion_runs`, `audit_logs`.
- Pydantic schemas for document metadata and manifest validation (`app/schemas/document.py`).
- Deterministic synthetic document generator (`scripts/generate_documents.py`) generating 5 documents (`DOC-001` through `DOC-005`, including adversarial payload in `DOC-005`) and `data/raw/documents/manifest.json`.
- Idempotent demo identity seeding script (`scripts/seed_users.py`).
- Phase 1 unit, security, and integration tests (`tests/`).

## Synthetic Document Catalogue

| Document ID | Title | Type | Access Level | Adversarial |
| --- | --- | --- | --- | --- |
| `DOC-001` | Fictional Financial Reporting Rules | `regulation` | `public` | No |
| `DOC-002` | Fictional Customer Data Protection Regulation | `regulation` | `public` | No |
| `DOC-003` | Internal Incident Response Policy | `internal_policy` | `internal` | No |
| `DOC-004` | Internal Access Management Policy | `internal_policy` | `internal` | No |
| `DOC-005` | Confidential Compliance Investigation Policy | `internal_policy` | `restricted` | Yes |

## Reproducing Phase 1 on Windows (PowerShell)

```powershell
cd D:\Projects\V-TEKI\Product_2\option-b-regulatory-docs
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\generate_documents.py
.\.venv\Scripts\python.exe -m app.database.init_db
.\.venv\Scripts\python.exe scripts\seed_users.py
.\.venv\Scripts\pytest.exe tests -v
```

Actual Phase 1 execution evidence is recorded in `evidence/phase-01-results.txt`.
