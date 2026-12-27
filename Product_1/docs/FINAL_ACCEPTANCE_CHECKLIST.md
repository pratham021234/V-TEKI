# RiskRadar — Final Acceptance Checklist

Central tracking document for Product 01 (Option A · Fraud & Risk Intelligence) of the V-TEKI Enterprise Intelligence assessment.

Every item must be verified by actual execution before being marked **Pass**.

| Req ID | Description | Priority | Status | Verification Method | Actual Verification Result |
| --- | --- | --- | --- | --- | --- |
| RR-01 | Four synthetic source datasets (`customers`, `devices`, `login_events`, `transactions`) plus post-period `reviewed_outcomes` generated reproducibly with fixed seed | Must | Pending | Run `scripts/generate_data.py --seed 42` twice and compare SHA-256 hashes + manifest | Pending execution |
| RR-02 | Required data-quality imperfections included (duplicates, missing IDs, inconsistent casing/whitespace, mixed timestamps, invalid timestamps/amounts/enums, shared devices, legacy blocked flags, post-period labels) | Must | Pending | Inspect `data/raw/dataset_manifest.json` and run ingestion | Pending execution |
| RR-03 | Normalization, validation, and quarantine pipeline isolates invalid records with traceable reason codes and raw payload | Must | Pending | Unit/integration tests + `GET /api/v1/ingestion/quarantine` + `evidence/ingestion-results.json` | Pending execution |
| RR-04 | Persistent SQLite storage with SQLAlchemy models, foreign keys, unique constraints, indexes, and schema versioning | Must | Pending | DB init + restart persistence test + `evidence/persistence-check.txt` | Pending execution |
| RR-05 | Idempotent ingestion: repeated ingestion does not double-count valid records or duplicate quarantine rows | Must | Pending | Run ingestion twice via CLI/API + `tests/challenge/test_duplicates.py` | Pending execution |
| RR-06 | At least eight documented point-in-time features (exceeds minimum of five) with observation-history metadata | Must | Pending | `docs/feature_dictionary.md` + `tests/unit/test_features.py` | Pending execution |
| RR-07 | Strict temporal leakage protection: events at or after `as_of` and post-period `reviewed_outcomes` excluded from historical features and scores | Must | Pending | `tests/challenge/test_temporal_leakage.py` | Pending execution |
| RR-08 | Deterministic 0–100 explainable additive risk score with capped contributions and risk categories | Must | Pending | `tests/unit/test_risk_scoring.py` + repeated scoring check | Pending execution |
| RR-09 | Central versioned reason-code registry, method version, feature version, and event-level supporting evidence | Must | Pending | `GET /api/v1/risk/customers/{id}` + `GET /api/v1/risk/methodology` + `evidence/risk-explanation.json` | Pending execution |
| RR-10 | Responsible scoring safeguards: shared device alone = 0 pts, `legacy_blocked` alone = 0 pts, missing data flagged (not silently penalized) | Must | Pending | `tests/challenge/test_shared_devices.py` + `tests/unit/test_risk_scoring.py` | Pending execution |
| RR-11 | Alternative ranking via Isolation Forest trained strictly on point-in-time features, with overlap/correlation/disagreement analysis and explicit unavailable state when prerequisites are unmet | Must | Pending | `tests/unit/test_anomaly_detection.py` + `POST /api/v1/risk/compare` + `evidence/model-comparison.json` | Pending execution |
| RR-12 | FastAPI versioned REST API (`/api/v1`) with Pydantic validation, structured sanitized errors, OpenAPI/Swagger docs, and health endpoint | Must | Pending | `tests/integration/test_risk_api.py` + live API verification | Pending execution |
| RR-13 | Ranked investigation queue API with filters, deterministic ordering, and pagination | Must | Pending | `GET /api/v1/risk/queue` + `evidence/risk-queue.json` | Pending execution |
| RR-14 | Customer profile, activity timeline, device analysis, and risk history APIs (404 for unknown customer) | Must | Pending | `tests/challenge/test_unknown_customer.py` + live API calls | Pending execution |
| RR-15 | Investigation case management: create, assign, update status/outcome/notes stored separately from `reviewed_outcomes` | Must | Pending | `tests/integration/test_investigations.py` + UI workflow | Pending execution |
| RR-16 | Append-only investigation history and system audit trail | Strong | Pending | `GET /api/v1/investigations/{id}/history` + `GET /api/v1/audit-logs` | Pending execution |
| RR-17 | Security & RBAC: signed bearer tokens, PBKDF2 password hashes, backend role enforcement (Admin vs Analyst), safe logging, parameterized queries, no secrets committed | Must | Pending | `tests/integration/test_security_rbac.py` + code inspection | Pending execution |
| RR-18 | Streamlit Executive Overview dashboard using 100% live backend data | Must | Pending | Live UI check + screenshot | Pending execution |
| RR-19 | Streamlit Investigation Queue screen with filters, sorting, and pagination | Must | Pending | Live UI check + screenshot | Pending execution |
| RR-20 | Streamlit Customer Detail & Investigation screen (evidence, timeline, devices, risk history, case panel) | Must | Pending | Live UI check + screenshot | Pending execution |
| RR-21 | Streamlit Data Quality, Ingestion Center & Quarantine Explorer (Admin-protected) | Strong | Pending | Live UI check + screenshot | Pending execution |
| RR-22 | Streamlit Model Comparison dashboard (Rules vs Isolation Forest + disagreement explanations + label disclaimer) | Strong | Pending | Live UI check + screenshot | Pending execution |
| RR-23 | Streamlit Case History & Audit Viewer | Strong | Pending | Live UI check + screenshot | Pending execution |
| RR-24 | Streamlit Methodology & Limitations page driven by backend API | Strong | Pending | Live UI check + screenshot | Pending execution |
| RR-25 | Automated test suite (unit, integration, challenge, security, temporal leakage, duplicates, persistence) passing | Must | Pending | `pytest tests/ -v --cov=app` -> `evidence/test-results.txt` | Pending execution |
| RR-26 | Failure cases properly handled and documented (malformed CSV, invalid rows, DB error, insufficient anomaly samples, unknown customer) | Must | Pending | `tests/challenge/test_failure_cases.py` + `evidence/failure-cases.md` | Pending execution |
| RR-27 | Honest label limitations documented and surfaced in UI, API, and docs (no misleading fraud accuracy claims) | Must | Pending | Inspect `docs/limitations.md`, model comparison API/UI | Pending execution |
| RR-28 | Complete documentation (`README.md`, `architecture.md`, `feature_dictionary.md`, `scoring_methodology.md`, `security.md`, `limitations.md`) and `.env.example` matching actual implementation | Must | Pending | File review + clean setup verification | Pending execution |
| RR-29 | Complete execution evidence (`test-results.txt`, `ingestion-results.json`, `risk-queue.json`, `risk-explanation.json`, `model-comparison.json`, `persistence-check.txt`, `execution-report.txt`, `failure-cases.md`, `screenshots/`) | Must | Pending | Inspect `evidence/` contents | Pending execution |
| RR-30 | Full end-to-end reviewer demonstration walkthrough succeeds on live backend + frontend | Must | Pending | Execute 7-step acceptance scenario + 5-min demo flow | Pending execution |
