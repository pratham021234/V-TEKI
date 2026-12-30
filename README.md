# V-TEKI AI Solution Engineer Assessment 2027

Complete, reproducible, local-first submission implementing all four enterprise AI solution engineering tracks — **100% synthetic data**, **zero paid external LLM APIs**, **zero hardcoded secrets**, and **608/608 passing automated tests**.

---

## Submission Documents

| Document | Purpose |
| --- | --- |
| [`ASSESSMENT_AUDIT.md`](ASSESSMENT_AUDIT.md) | Complete repository audit comparing Options A–D against checked-in blueprints (incl. explicit note on missing original PDF) |
| [`EXECUTION_EVIDENCE.md`](EXECUTION_EVIDENCE.md) | Verified `2026-12-30` test runs, SQLite integrity checks, live FastAPI probes, security scan results, and screenshot inventory |
| [`TECHNICAL_DECISION_NOTE.md`](TECHNICAL_DECISION_NOTE.md) | Concise engineering design & trade-off note (≤ 6 pages PDF) covering all four options |
| [`AI_USAGE_NOTE.md`](AI_USAGE_NOTE.md) | Honest AI usage disclosure (≤ 1 page) with commit spans and pending candidate hours confirmation |
| [`FINAL_SUBMISSION_CHECKLIST.md`](FINAL_SUBMISSION_CHECKLIST.md) | Submission gate checklist (`PASS` / `FAIL` / `PENDING` / `NOT APPLICABLE`) |

---

## Four Assessment Options Overview

| Option | Product | Directory | Core Focus | ORM Tables | API Paths | Verified Tests | Screenshots |
| --- | --- | --- | --- | ---: | ---: | --- | --- |
| **A** | **RiskRadar** | [`Product_1/`](Product_1/README.md) | Fraud & risk prioritization: point-in-time features (`< as_of`), deterministic `R01–R06` scoring, Isolation Forest comparison, 7-state case workflow | 24 | 70 | **140/140** | [9 PNGs](Product_1/evidence/screenshots/README.md) |
| **B** | **RegIntel** | [`Product_2/option-b-regulatory-docs/`](Product_2/option-b-regulatory-docs/README.md) | Regulatory doc intelligence: exact `[start, end)` offsets, mandatory obligation register, SQL pre-retrieval RBAC (FTS5), 11-check citations, prompt-injection defense | 9 (+FTS5) | 15 | **127/127** | [10 PNGs](Product_2/option-b-regulatory-docs/evidence/README.md) |
| **C** | **WorkFlowGuard** | [`Product_3/option-c-agentic-workforce/`](Product_3/option-c-agentic-workforce/README.md) | Deterministic workflow orchestration (not LLM agents): `Decimal` IDR parsing, fail-closed YAML policy, human approval gate, durable idempotency, 4 mock adapters | 7 | 22 | **286/286** | [12 PNGs](Product_3/option-c-agentic-workforce/evidence/stage-10/) |
| **D** | **DataSentinel** | [`Product_4/option-d-data-governance/`](Product_4/option-d-data-governance/README.md) | Data governance & privacy: aggregate-only in-memory profiling, zero raw-sample persistence, contextual false-positive guards, explicit uncertainty, YAML policies | 10 | 24 | **55/55** | [8 PNGs](Product_4/option-d-data-governance/evidence/README.md) |

---

## Architecture & Technology Stack

Every option follows the same disciplined **decoupled modular monolith** pattern:

```text
Streamlit UI (HTTP-only; zero DB/ML/CSV imports)
        │  HTTP / JSON
        ▼
FastAPI REST Backend (Pydantic v2 validation, sanitized errors, RBAC/policy boundaries)
        │
        ▼
Domain Services (deterministic rules, SQLAlchemy 2.x ORM, append-only audit logs)
        │
        ▼
SQLite Database (PRAGMA foreign_keys = ON, WAL mode)
```

**Core stack:** Python `3.11.6`, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.x, SQLite (with FTS5 in RegIntel), Pandas, Scikit-learn + Joblib + Plotly (RiskRadar), PyYAML (WorkFlowGuard & DataSentinel), Altair (WorkFlowGuard & DataSentinel), HTTPX, Streamlit, Pytest.

---

## Repository Structure

> Existing directory names (`Product_1/`, `Product_2/option-b-regulatory-docs/`, `Product_3/option-c-agentic-workforce/`, `Product_4/option-d-data-governance/`) were intentionally preserved rather than renamed so that Windows `.venv` launchers, internal evidence references, and Git history stay unbroken and reproducible.

```text
V-TEKI/
├── README.md
├── ASSESSMENT_AUDIT.md
├── EXECUTION_EVIDENCE.md
├── TECHNICAL_DECISION_NOTE.md
├── AI_USAGE_NOTE.md
├── FINAL_SUBMISSION_CHECKLIST.md
├── Product_1/                              # Option A — RiskRadar (+ blueprint.txt, evidence/)
├── Product_2/
│   ├── blueprint.txt
│   └── option-b-regulatory-docs/           # Option B — RegIntel (+ evidence/)
├── Product_3/
│   ├── Blueprint.txt
│   └── option-c-agentic-workforce/         # Option C — WorkFlowGuard (+ evidence/)
└── Product_4/
    ├── Blueprint.txt
    └── option-d-data-governance/           # Option D — DataSentinel (+ evidence/)
```

---

## Quick Start & Verification (Windows PowerShell)

Each project ships with its own isolated `.venv` (Python 3.11.6). Run backend and dashboard in two separate PowerShell windows (using distinct ports if running multiple projects simultaneously).

### Option A — RiskRadar (`Product_1`)
```powershell
cd D:\Projects\V-TEKI\Product_1
.\.venv\Scripts\python.exe -m pytest -v --tb=short
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Terminal 2:
.\.venv\Scripts\python.exe -m streamlit run app\ui\dashboard.py --server.port 8501
```
*(Local demo accounts are created by `python -m app.database.init_db`; passwords are read from local `.env`, template in `Product_1/.env.example`.)*

### Option B — RegIntel (`Product_2\option-b-regulatory-docs`)
```powershell
cd D:\Projects\V-TEKI\Product_2\option-b-regulatory-docs
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# Terminal 2:
$env:REGINTEL_API_BASE_URL = "http://127.0.0.1:8001"
.\.venv\Scripts\python.exe -m streamlit run app\ui\dashboard.py --server.port 8502
```

### Option C — WorkFlowGuard (`Product_3\option-c-agentic-workforce`)
```powershell
cd D:\Projects\V-TEKI\Product_3\option-c-agentic-workforce
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short
$env:DATABASE_URL = "sqlite:///./data/workflowguard_demo.db"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8003
# Terminal 2:
$env:WORKFLOWGUARD_API_BASE_URL = "http://127.0.0.1:8003"
.\.venv\Scripts\python.exe -m streamlit run app\ui\dashboard.py --server.port 8503
```

### Option D — DataSentinel (`Product_4\option-d-data-governance`)
```powershell
cd D:\Projects\V-TEKI\Product_4\option-d-data-governance
.\.venv\Scripts\python.exe -m pytest tests -v --tb=short
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8004
# Terminal 2:
$env:DATASENTINEL_API_URL = "http://127.0.0.1:8004"
.\.venv\Scripts\python.exe -m streamlit run dashboard\app.py --server.port 8504
```

*For fresh database/data generation commands, see each project's own README.*

---

## Security & Synthetic-Data Policy

- **100% synthetic data:** Reserved fictional domains (`example.test`), reserved phones (`555-01xx`), fictional `9900...` national IDs, fictional documents (`DOC-001–DOC-005`), and mock enterprise adapters (`simulated: true`). No real customer or employee data is used anywhere.
- **No committed secrets:** Zero real `.env` files committed; static scans returned `0` hits across all four projects for API keys, private keys, unsafe deserialization, `shell=True`, wildcard CORS, `eval`/`exec`, or interpolated SQL.
- **Assessment-prototype honesty:** Options B and C use local dev identity headers (`X-Demo-User-Id`, `X-Employee-Id`) and Option D uses self-declared reviewer names — these are **not** production SSO/OIDC authentication. Option A uses PBKDF2 + HMAC-SHA256 bearer tokens with local dev defaults in `.env.example` that must be overridden outside local evaluation.

---

## Key Known Limitations

1. Original revised assessment PDF (`V-TEKI_AI_Solution_Engineer_Assessment_2027_Candidate_v2.0.pdf`) is not checked into this repo; audit was performed against the four checked-in blueprint files.
2. Assessment prototypes running single-node SQLite — no TLS/WAF/rate limiting, PostgreSQL/Alembic, cloud connectors, or live external integrations.
3. No multi-tenant organization isolation across independent customers.
4. WorkFlowGuard implements deterministic orchestration (not autonomous LLM agents); DataSentinel implements governance-entity lineage (not cross-system column-to-column pipeline lineage).
5. Candidate's exact effort hours per option in [`AI_USAGE_NOTE.md`](AI_USAGE_NOTE.md) await candidate confirmation.
