# RiskRadar — Explainable Fraud Risk Investigation & Prioritization Platform

> **Product 01 · Option A (Fraud & Risk Intelligence)** — V-TEKI Enterprise Intelligence Assessment  
> *Know which customers deserve investigation first, understand why, and give analysts the evidence to make informed decisions.*

RiskRadar is a complete, reproducible, modular-monolith risk investigation platform built with **FastAPI**, **SQLAlchemy + SQLite**, **Pandas**, **Scikit-learn (Isolation Forest)**, **Plotly**, and **Streamlit**.

**Product Philosophy:** RiskRadar prioritizes human investigations. It does **not** automatically declare customers fraudulent, block accounts, treat `legacy_blocked` as confirmed fraud, or claim fraud-detection accuracy unsupported by sparse post-period labels.

> **Submission layout note:** This directory corresponds to `option-a-fraud-risk/` in the V-TEKI Enterprise Intelligence repository structure.

---

## Key Capabilities

- **Data Engineering & Quality**: Reproducible synthetic generator (`--seed 42`) producing `customers.csv`, `devices.csv`, `login_events.csv`, `transactions.csv`, post-period `reviewed_outcomes.csv`, and `dataset_manifest.json` with SHA-256 checksums. Includes normalization, validation, traceable quarantine, duplicate deduplication, idempotent ingestion, and run history.
- **Point-in-Time Feature Engineering (`features-v1.0`)**: 12 documented point-in-time features strictly enforcing `event_timestamp < as_of` (UTC), excluding post-period `reviewed_outcomes`, and classifying observation history (`sufficient`, `limited_history`, `no_activity`, `missing_device_info`).
- **Explainable Risk Scoring (`risk-rules-v1.0`)**: Deterministic additive 0–100 score capped at 100, central versioned reason-code registry, event-level evidence traceability, historical trend snapshots, and built-in safeguards (shared device alone = 0 pts, `legacy_blocked` alone = 0 pts).
- **Alternative Ranking (`isolation-forest-v1.0`)**: Unsupervised `IsolationForest(n_estimators=100, contamination="auto", random_state=42)` trained strictly on active point-in-time features at `as_of`, with Top-K overlap, Spearman rank correlation, disagreement explanations, standardized feature drivers, and explicit `unavailable` handling when prerequisites are unmet.
- **Investigation Case Management**: Prioritized filterable queue, customer detail workspace, activity timeline, device-sharing analysis, case creation/assignment/outcomes (`confirmed_fraud`, `confirmed_legitimate`, `inconclusive`, `requires_follow_up`) stored separately from `reviewed_outcomes`, append-only `investigation_history`, and system `audit_logs`.
- **Security & RBAC**: PBKDF2-HMAC-SHA256 salted password hashes, HMAC-SHA256 signed bearer tokens, backend-enforced Analyst vs Administrator roles, structured sanitized JSON error responses, parameterized ORM queries, and redacted logging.

---

## Architecture

```text
Streamlit UI (app/ui/*)  ──HTTP JSON + Bearer Token──►  FastAPI (/api/v1)  ──►  Services (app/services/*)  ──►  SQLite (SQLAlchemy ORM)
```

The Streamlit presentation layer never accesses SQLite or calculates risk scores directly.

---

## Clean-Environment Setup (Windows / macOS / Linux)

### 1. Create virtual environment and install dependencies

```bash
python -m venv .venv
```

Activate on Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Activate on Windows CMD:

```cmd
.venv\Scripts\activate
```

Activate on macOS / Linux:

```bash
source .venv/bin/activate
```

Install pinned packages:

```bash
pip install -r requirements.txt
```

### 2. Configure environment (optional for local defaults)

```bash
cp .env.example .env
```

Default seeded local demo accounts (override via `.env` for non-demo use):

| Role | Username | Default Password (`.env.example`) |
| --- | --- | --- |
| Administrator | `admin` | `Admin!RiskRadar2026` |
| Analyst | `analyst` | `Analyst!RiskRadar2026` |
| Analyst | `analyst2` | `Analyst!RiskRadar2026` |

### 3. Generate reproducible synthetic datasets

```bash
python scripts/generate_data.py --seed 42
```

### 4. Initialize database & run idempotent ingestion

```bash
python -m app.database.init_db
python scripts/run_ingestion.py
```

Re-running `python scripts/run_ingestion.py` skips all existing valid records and creates `0` duplicate quarantine rows.

### 5. Start the FastAPI backend

```bash
uvicorn app.main:app --reload --port 8000
```

- API root: `http://127.0.0.1:8000`
- Health check: `http://127.0.0.1:8000/api/v1/health`
- Interactive Swagger / OpenAPI docs: `http://127.0.0.1:8000/docs`

### 6. Start the Streamlit investigation dashboard (second terminal)

```bash
streamlit run app/ui/dashboard.py
```

- Dashboard UI: `http://localhost:8501`

### 7. Generate execution evidence & run automated tests

```bash
python scripts/generate_evidence.py
pytest tests/ -v --cov=app --cov-report=term-missing
```

---

## Five-Minute Reviewer Demonstration Script

| Time | Step | What to Show |
| --- | --- | --- |
| 0:00–0:40 | **Executive Overview** | Sign in as `admin`, show live KPIs, risk distribution, risk trend across historical cutoffs, and daily activity. |
| 0:40–1:20 | **Data Quality & Ingestion** | Open **Data Quality & Ingestion**, trigger ingestion again to prove idempotency (0 new inserts, 0 new quarantine rows), and filter **Quarantine Explorer** by `MISSING_CUSTOMER_ID` / `NEGATIVE_OR_ZERO_AMOUNT` / `PRE_PERIOD_REVIEW_DATE`. |
| 1:20–2:10 | **Prioritized Queue** | Open **Investigation Queue**, filter by `critical` / `high`, sort deterministically, and open `CUST-1001`. |
| 2:10–3:00 | **Customer Investigation** | Inspect reason-code breakdown, event-level evidence IDs, risk history chart, activity timeline (`< as_of`), device analysis, and open/update an investigation case with append-only history. |
| 3:00–3:40 | **Model Comparison** | Open **Model Comparison**, show Rule Score vs Isolation Forest scatter plot, Top-20 overlap, Spearman correlation, `anomaly_only` vs `rules_only` disagreements, and the post-period label limitation notice. |
| 3:40–4:20 | **Responsible Safeguards** | Inspect `CUST-1059` (legitimate family shared device → score **0**) and `CUST-1079` (`legacy_blocked=true` → score **0**). |
| 4:20–5:00 | **Tests, RBAC & Limitations** | Sign in as `analyst` to show HTTP `403` on Admin-only endpoints (audited in `audit_logs`), open **Methodology & Limitations**, and review `evidence/test-results.txt` and `docs/FINAL_ACCEPTANCE_CHECKLIST.md`. |

---

## API Overview (`/api/v1`)

- `GET /health` · `POST /auth/login` · `GET /auth/me`
- `POST /ingestion/run` *(Admin)* · `GET /ingestion/runs` · `GET /ingestion/runs/{run_id}` · `GET /ingestion/quarantine` *(Admin)* · `GET /ingestion/manifest`
- `GET /customers` · `GET /customers/{id}` · `GET /customers/{id}/activity` · `GET /customers/{id}/devices`
- `POST /features/generate` · `GET /features/{customer_id}`
- `GET /risk/methodology` · `POST /risk/score` · `POST /risk/score/batch` *(Admin)* · `GET /risk/queue` · `GET /risk/customers/{id}` · `POST /risk/compare`
- `GET /investigations` · `POST /investigations` · `GET /investigations/{id}` · `PATCH /investigations/{id}` · `GET /investigations/{id}/history`
- `GET /analytics/overview` · `GET /audit-logs` *(Admin)* · `GET /reviewed-outcomes`

---

## Documentation & Evidence

- [`docs/FINAL_ACCEPTANCE_CHECKLIST.md`](docs/FINAL_ACCEPTANCE_CHECKLIST.md)
- [`docs/architecture.md`](docs/architecture.md)
- [`docs/feature_dictionary.md`](docs/feature_dictionary.md)
- [`docs/scoring_methodology.md`](docs/scoring_methodology.md)
- [`docs/security.md`](docs/security.md)
- [`docs/limitations.md`](docs/limitations.md)
- [`evidence/execution-report.txt`](evidence/execution-report.txt)
- [`evidence/test-results.txt`](evidence/test-results.txt)
- [`evidence/ingestion-results.json`](evidence/ingestion-results.json)
- [`evidence/risk-queue.json`](evidence/risk-queue.json)
- [`evidence/risk-explanation.json`](evidence/risk-explanation.json)
- [`evidence/model-comparison.json`](evidence/model-comparison.json)
- [`evidence/persistence-check.txt`](evidence/persistence-check.txt)
- [`evidence/failure-cases.md`](evidence/failure-cases.md)
- `evidence/screenshots/` — actual live UI captures
