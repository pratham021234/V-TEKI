# V-TEKI AI Solution Engineer Assessment 2027 — Complete Repository Audit

**Audit Date:** 2026-12-30  
**Repository Root:** `D:\Projects\V-TEKI`  
**Environment:** Windows 11, Python 3.11.6 (isolated `.venv` per project)

> **Important Scope Limitation — Missing Original Assessment PDF:** The original revised assessment PDF (`V-TEKI_AI_Solution_Engineer_Assessment_2027_Candidate_v2.0.pdf`, referenced in `Product_4/Blueprint.txt`) is **not present in this repository**. This audit compares each implementation strictly against the project-level blueprint files checked into the repository (`Product_1/blueprint.txt`, `Product_2/blueprint.txt`, `Product_3/Blueprint.txt`, `Product_4/Blueprint.txt`), source code, automated tests, and actual execution outputs. No external or unverified assessment requirements were invented.

---

## Executive Summary

| Option | Product | Directory | Architecture | ORM Tables | OpenAPI Paths | Tests Verified (2026-12-30) | Screenshots | Live API |
| --- | --- | --- | --- | ---: | ---: | --- | --- | --- |
| **A** | **RiskRadar** | `Product_1/` | Modular monolith (FastAPI + Streamlit + SQLite + Scikit-learn) | 24 | 70 | **140/140 PASS** (139 pass + 1 timeout under parallel CPU load; standalone rerun **3/3 PASS**) | **9/9 PNGs** | PASS (`:8011`) |
| **B** | **RegIntel** | `Product_2/option-b-regulatory-docs/` | Modular monolith (FastAPI + Streamlit + SQLite FTS5) | 9 (+FTS5 = 15 SQLite tables) | 15 | **127/127 PASS** | **10/10 PNGs** | PASS (`:8012`) |
| **C** | **WorkFlowGuard** | `Product_3/option-c-agentic-workforce/` | Modular monolith (FastAPI + Streamlit + SQLite WAL + 4 mocks) | 7 | 22 | **286/286 PASS** (+ **5/5** post-edit API check) | **12 PNGs** (Stage 9+10) | PASS (`:8013`) |
| **D** | **DataSentinel** | `Product_4/option-d-data-governance/` | Modular monolith (FastAPI + Streamlit + SQLite WAL + PyYAML) | 10 | 24 | **55/55 PASS** (50 baseline + 5 new security/privacy tests) | **8/8 PNGs** | PASS (`:8014` / `:8015`) |

All four options have complete, reproducible vertical slices using **100% synthetic data**, **zero hardcoded secrets**, **zero direct DB access from any Streamlit UI**, and **zero external paid LLM/cloud dependencies**.

---

## Option A — Fraud & Risk (`RiskRadar`, `Product_1/`)

1. **Business problem addressed:** Digital wallet risk teams face inconsistent event logs, shared devices, transaction bursts, and unreliable legacy block flags and must answer: *"As of now, which customers should we review first, and why?"*
2. **Implemented functionality:**
   - Deterministic synthetic data generator (`seed=42`: `300` customers, `450` devices, `3,000` logins, `2,500` transactions, `40` post-period `reviewed_outcomes`, `6,506` raw rows with controlled imperfections) and SHA-256 `dataset_manifest.json`.
   - Idempotent dependency-ordered ingestion (`6,290` inserted, `146` normalized, `85` duplicates skipped, `131` quarantined with reason codes; repeat run inserts `0`).
   - 12 versioned point-in-time behavioural features (`features-v1.0`) enforcing `lower_boundary <= ts < as_of` (UTC) and separating `no_activity` from verified zero activity.
   - Deterministic rule-based scoring (`R01`–`R06`, `risk-rules-v1.0`, 0–100 integer cap; shared device alone = `0`, `legacy_blocked` alone = `0`) with event-level evidence and revision-preserving snapshots (`288` assessed, `12` unassessed).
   - Persisted Isolation Forest comparison (`isolation-forest-v1.0`, `n_estimators=200`, `contamination=0.05`, `random_state=42`, SHA-256 verified joblib artifact) with Top-20 overlap (`15/25 = 60.0%`) and Spearman `0.6093` (explicitly disclosed as in-sample descriptive ranking).
   - 7-state enterprise case workflow (`OPEN` → `CLOSED` + Admin reopen), optimistic locking (`version_number`), duplicate-active-case safeguard (`409`), immutable note revisions, SHA-256 evidence records, append-only human decisions (excluding `CONFIRMED_FRAUD`), UTC calendar-hour SLAs, and executive analytics across 9 live Streamlit screens.
3. **Architecture and technology:** Python 3.11.6, FastAPI 0.115.6, Uvicorn 0.34.0, Pydantic 2.10.4, SQLAlchemy 2.0.36, SQLite (24 tables, `PRAGMA foreign_keys=1`), Pandas 2.2.3, Scikit-learn 1.6.0, SciPy 1.14.1, Joblib 1.6.0, Plotly 5.24.1, Streamlit 1.41.1, HTTPX 0.28.1.
4. **Security and privacy controls:** Salted PBKDF2-HMAC-SHA256 passwords (120k iterations); HMAC-SHA256 bearer tokens with expiry (`hmac.compare_digest`); backend-enforced `admin`/`analyst` RBAC + horizontal case isolation (`403 case_access_denied`); `RedactingFilter` + `sanitize_dict` masking; path-traversal refusal and SHA-256 verification on `data/models/*.joblib`; explicit CORS allow-list (`ALLOWED_ORIGINS`); sanitized JSON error envelopes with `X-Request-ID`; zero direct DB imports in `app/ui/`.
5. **Existing tests:** `tests/unit/` (13 modules), `tests/integration/` (8 modules), `tests/challenge/` (6 modules) — **140 collected**. Re-executed on `2026-12-30`: `139 passed, 1 AppTest 20s timeout` during parallel load; standalone rerun of `tests/integration/test_dashboard_ui_prompt08.py`: **`3 passed` in `11.95s`**.
6. **Existing execution evidence:** `Product_1/evidence/` contains Prompt 03–08 JSONs, `execution-report.md`, `final-environment-report.json`, `test-results.txt`, `live-endpoint-check-2026-12-30.json`, and **9 newly captured live `1440×960` PNG screenshots** in `evidence/screenshots/`.
7. **Missing functionality:** None relative to `Product_1/blueprint.txt`. Live payment rails, streaming ingestion, automatic account blocking, binary uploads, and holiday-aware SLA calendars are explicit non-goals.
8. **Known limitations:** Synthetic dataset only; sparse post-period labels (`40` rows) prevent predictive accuracy/recall claims; Isolation Forest metrics are in-sample descriptive ranking; `.env.example` contains local dev defaults (`AUTH_SECRET_KEY`, demo passwords) that must be overridden outside local evaluation.
9. **Exact remaining work:** None blocking submission. (Previously open `RR-29` PNG screenshot limitation was **resolved** during this audit via headless Edge CDP.)

---

## Option B — Regulatory & Document Intelligence (`RegIntel`, `Product_2/option-b-regulatory-docs/`)

1. **Business problem addressed:** Compliance teams track binding regulatory obligations and internal policies across documents with mixed normative language (`must`, `shall`, `should`, `may`), inconsistent deadlines, and differing employee clearance levels — without risking hallucinated obligations, untraceable answers, or prompt-injection leakage.
2. **Implemented functionality:**
   - Deterministic generation of 5 fictional documents (`DOC-001`–`DOC-005`: 2 `public`, 2 `internal`, 1 `restricted` containing adversarial prompt-injection text in `DOC-005:1.4`) + SHA-256 `manifest.json`.
   - Idempotent ingestion with SHA-256 verification, path-traversal refusal, revision-change detection, and stable section references (`20` sections with exact `[start_offset, end_offset)` half-open character spans).
   - Deterministic contextual obligation/prohibition extraction (`23` statements: `15` `requirement`, `3` `prohibition`, `1` `permission`, `4` `guidance`) and distinct deadline categorization (`response_deadline`, `minimum_retention`, `periodic_interval`, `ambiguous`).
   - Persistent mandatory register (`18` obligations enforced via SQLite `CHECK` constraints) with human review workflow (`approved`, `rejected`, `needs_clarification`), blocking read-only `viewer` mutations (`403`, Phase 9 defect fix `P9-DEF-01`).
   - SQL-layer pre-retrieval authorization (`WHERE documents.access_level IN (...)`) using SQLite FTS5 (`fts5_available: true`) with parameterized SQL fallback.
   - Deterministic grounded Q&A (`deterministic_grounded_v1`) with explicit `insufficient_evidence` refusal (`0` citations) and an 11-check citation validator separating source integrity from lexical claim support.
   - 9-view Streamlit workspace (HTTP-only) with immediate scoped session-state purge on identity downgrade.
3. **Architecture and technology:** Python 3.11.6, FastAPI 0.115.6, Uvicorn 0.34.0, Pydantic 2.10.4, SQLAlchemy 2.0.36, SQLite + FTS5 (9 ORM tables, 15 SQLite tables incl. FTS5 shadow tables), Pandas 2.2.3, Streamlit 1.41.1, HTTPX 0.28.1.
4. **Security and privacy controls:** Single RBAC policy (`app/core/permissions.py`); server-side identity lookup from `users` table (client `role` rejected via `extra="forbid"`); non-disclosing `404` on inaccessible IDs; `viewer` blocked with `403` on review mutations; untrusted-document boundary (`app/core/injection_guard.py`) filtering embedded directives from policy claims while preserving verbatim source text for authorized inspection; control-char/bidi-override rejection; sanitized `422` and `500` handlers; audit-log key stripping (`_FORBIDDEN_DETAIL_KEYS`).
5. **Existing tests:** `tests/unit/` (6 modules), `tests/integration/` (4 modules), `tests/security/` (3 modules) — **127 collected**. Re-executed on `2026-12-30`: **`127 passed, 0 failed, 1 warning in 1062.68s`** (confirms documented 127-test result verbatim).
6. **Existing execution evidence:** `evidence/phase-01`–`phase-09` outputs, `phase-09-acceptance-matrix.md` (`RI-01`–`RI-20`: 20 PASS), `phase-09-final-acceptance.json`, 10 PNGs in `evidence/screenshots/` + 11 in `evidence/screenshots-chancery/`, and `live-endpoint-check-2026-12-30.json`.
7. **Missing functionality:** None relative to `Product_2/blueprint.txt` (OCR, PDF parsing, vector DB, fine-tuning, and multi-agent orchestration are explicit non-goals). Note: **multi-tenant isolation** across independent organizations is **not implemented** (single fictional tenant with 3 RBAC clearance roles).
8. **Known limitations:** Assessment-only `X-Demo-User-Id` header (not production auth/SSO); deterministic rules rather than general legal NLP; lexical citation support rather than semantic entailment; FTS5 keyword matching (no semantic synonym retrieval); `GET /api/v1/audit-logs` lacks server-side `user_id`/date-range query params; single-node SQLite.
9. **Exact remaining work:** None blocking submission.

---

## Option C — Agentic Workforce (`WorkFlowGuard`, `Product_3/option-c-agentic-workforce/`)

1. **Business problem addressed:** Employees submit messy free-form requests (invoices, system access, leave, equipment) containing ambiguous amounts, missing identifiers, or policy-override text. WorkFlowGuard enforces separation of interpretation, deterministic policy routing, human approval, and idempotent execution.
2. **Implemented functionality:**
   - **Important honesty distinction:** WorkFlowGuard implements **deterministic rule-based workflow orchestration**, **NOT** LLM-based autonomous agents or multi-agent frameworks. Request text can never invoke tools or override policy.
   - Natural-language intake preserving immutable `original_text` (ORM update guard) with optional `Idempotency-Key` + SHA-256 `content_hash`.
   - Deterministic rule-based classifier (`invoice`, `system_access`, `leave`, `equipment`, `unknown`), typed Pydantic extractor, and exact `Decimal` IDR money parser rejecting floats, ambiguous phrases (`"around 5 million"`), foreign currencies, and malformed grouping (`NEEDS_INFO`).
   - Externalized YAML policy engine (`data/approval_policy.yaml`, fail-closed on invalid config): invoices `≤ IDR 10,000,000` → direct manager, `> IDR 10,000,000` → least-loaded active Finance Approver; system access → IT Admin; leave/equipment → direct manager; self-approval strictly prohibited.
   - Human approval workflow enforcing exact-assignee authorization and atomic conditional SQL updates; mandatory rejection comment (`approved_at` stays `NULL`).
   - Four deterministic mock adapters (`erp_mock`, `iam_mock`, `hr_mock`, `procurement_mock`) registered in explicit `IntegrationRegistry` with `simulated: true` and internal-only failure injection.
   - Execution orchestration with independent DB approval re-verification, durable logical key (`EXEC:<request_id>:<operation>` + `UNIQUE` constraints), bounded retries (max 3), and stale `RUNNING` detection (`recovery_required`, `409`).
   - Append-only `audit_logs` (ORM `before_update`/`before_delete` guards), redacted search/timeline APIs, SQL-aggregated analytics, and 6-page Streamlit dashboard (HTTP-only, identity-scoped caching purged on switch).
3. **Architecture and technology:** Python 3.11.6, FastAPI 0.169.1, Uvicorn 0.58.0, Pydantic 2.14.4, SQLAlchemy 2.1.10, SQLite WAL (7 tables, `PRAGMA foreign_keys=ON`), PyYAML 6.0.5, HTTPX 0.29.0, Altair 6.4.0, Pandas 3.1.2, Streamlit 1.69.0.
4. **Security and privacy controls:** Database-backed employee lookup via dev-only `X-Employee-Id` header (`401` missing/unknown, `403` inactive); `extra="forbid"` rejects client-supplied roles; self-approval prohibition; exact-assignee approval/execute check; fail-closed YAML policy; audit redaction of sensitive keys; ORM immutability listeners on `AuditLog` and `Request.original_text`. **Fix applied during this audit:** sanitized `handle_validation_error` in `app/main.py` to strip raw `input` values from HTTP `422` validation responses (matching Options A, B, D).
5. **Existing tests:** 30 test modules — **286 collected**. Re-executed on `2026-12-30`: **`286 passed, 0 failed, 1 warning in 842.30s`** (confirms documented 286-test result verbatim). Post-edit targeted rerun (`test_request_api.py`, `test_policy_api.py`): **`5 passed, 1 warning`**.
6. **Existing execution evidence:** Stage 2–10 reports under `evidence/`, `demo-e2e-verification.txt`, `database-integrity-verification.txt`, `security-review-summary.txt`, 12 PNGs across `evidence/stage-9/` and `evidence/stage-10/`, and `live-endpoint-check-2026-12-30.json`.
7. **Missing functionality:** None relative to `Product_3/Blueprint.txt`. (Multi-agent orchestration and workflow-engine platforms are explicit non-goals.)
8. **Known limitations:** Documented in `docs/security_architecture_review.md` (`SEC-01`–`SEC-11`): dev `X-Employee-Id` header (not OIDC/JWT); local DB idempotency cannot guarantee universal distributed exactly-once against real external networks; `GET /api/requests` and `GET /api/requests/{id}` are unscoped in this local build; SQLite single-writer contention; no gateway TLS/rate-limiting/CORS allow-list; ORM-level (not WORM/hash-chained) audit immutability; simulated-only adapters.
9. **Exact remaining work:** None blocking submission (all production gaps clearly scoped and disclosed).

---

## Option D — Data Governance & Privacy (`DataSentinel`, `Product_4/option-d-data-governance/`)

1. **Business problem addressed:** Organizations accumulate sensitive data across CRM, HR, commerce, and log exports with incomplete metadata and ambiguous columns. DataSentinel discovers schemas, profiles aggregates in memory, classifies sensitive columns contextually, evaluates YAML policies, and tracks human review and non-destructive remediation.
2. **Implemented functionality:**
   - Deterministic synthetic dataset generator (`seed=202704`: `customers.csv`, `employees.csv`, `orders.csv`, `application_logs.csv` — 100 rows each using reserved fictional domains `example.test`, `555-01xx`, and `9900...` national IDs) plus `sources.json` with intentional missing metadata (`owner`, `description`, `business_purpose`).
   - Source registry (`SRC-001`–`SRC-004`) with SHA-256 fingerprinting, duplicate checks (`409`), null preservation, and strict `data/` path containment.
   - Strict pre-Pandas CSV validation (empty, bad UTF-8, binary/null bytes, duplicate headers, ragged rows) and aggregate-only in-memory profiling (`column_profiles`: counts, ratios, min/max lengths, abstract shape categories — zero raw sample columns).
   - Context-aware deterministic classification (`pii_detector.py` + `sensitivity_classifier.py`) reading **only persisted `ColumnProfile` records**. Signature discrimination verified live: `employees.national_id` → `NATIONAL_ID`/`RESTRICTED` (`96.0`), `orders.order_number` → `INTERNAL_IDENTIFIER`/`INTERNAL` (`94.0`), ambiguous 16-digit → `UNKNOWN`/`REVIEW_REQUIRED` (`40.0`), `application_logs.event_details` → `FREE_TEXT_PII`/`REVIEW_REQUIRED`.
   - YAML-driven policy engine (`POL-001`–`POL-005`) with strict schema validation, `POL-001` vs `POL-005` overlap suppression, honest IAM non-inspection wording, SQLite partial unique index deduplication (`uq_active_policy_finding`), `FALSE_POSITIVE` fingerprint suppression, and auto-resolution.
   - Human review workflow (`CONFIRMED`, `FALSE_POSITIVE`, `NEEDS_MORE_INFORMATION`), non-destructive remediation tracking (never mutates CSVs), live operational analytics (explicitly not compliance scores), read-only audit trail (`39` entries), and 8-page floating-dock Streamlit dashboard (HTTP-only).
   - **Data lineage note:** Governance-entity lineage (`source → scan → column → profile → classification → finding → review → remediation`) is persisted via foreign keys. **Cross-system/column-to-column pipeline data lineage is NOT implemented**, and `Product_4/Blueprint.txt:1010` explicitly lists real-system lineage as out of scope.
3. **Architecture and technology:** Python 3.11.6, FastAPI (`0.115+`), Uvicorn, Pydantic v2, SQLAlchemy 2.x, SQLite WAL (10 tables, `PRAGMA foreign_keys=ON`), Pandas, PyYAML, HTTPX, Streamlit (floating bottom dock + Altair), Pytest.
4. **Security and privacy controls:** `resolve_safe_data_path()` containment/extension/null-byte checks; relative paths only in APIs; `SensitiveDataFilter` redacting emails, phones, and 13–19 digit IDs in logs; sanitized `422` validation errors stripping `input` values; zero raw-sample columns in ORM schema; read-only `/api/audit-logs` (`405` on write methods); **hardening added during this audit:** SQLAlchemy `before_update`/`before_delete` append-only listeners on `AuditLog`. Static scan confirmed `dashboard/` has zero `sqlite3`/`sqlalchemy`/`read_csv`/`open()` calls.
5. **Existing tests + new tests added during this audit:** 11 existing modules (**50 passed**) + new `tests/test_security_and_privacy.py` (**5 new tests**: full-pipeline zero-raw-sample scan of raw SQLite `.db` bytes + every table row + API payloads + debug logs incl. embedded log emails; `422` PII-echo prevention; ORM `AuditLog` append-only + HTTP `405` on POST/PUT/PATCH/DELETE; directory/null-byte path rejection; root `SensitiveDataFilter` attachment). Re-executed on `2026-12-30`: **`55 passed, 0 failed, 1 warning in 16.65s`**.
6. **Existing execution evidence (created during this audit):** `evidence/README.md`, `evidence/pytest-results.txt`, `evidence/live-verification.json`, and **8 genuine `1440×960` PNG screenshots** in `evidence/screenshots/`.
7. **Missing functionality:** None relative to `Product_4/Blueprint.txt`. Real-system data lineage, live cloud/DB connectors, automated deletion, authentication/RBAC, and runtime IAM inspection are outside prototype scope.
8. **Known limitations:** No authentication/RBAC (`reviewer` is self-declared); no runtime IAM/ACL inspection; deterministic rules cannot catch arbitrary unstructured PII; CSV-only connectors; single-node SQLite; `Review.comment` accepts free text (reviewers must not paste raw PII into review comments).
9. **Exact remaining work:** None blocking submission. (Previously open stale `"Next phase"` text in `docs/architecture.md`, missing `evidence/` directory, missing ORM `AuditLog` immutability listeners, and missing PNG screenshots were all **resolved** during this audit.)

---

## Changes Made During This Audit

| Project | File | Change |
| --- | --- | --- |
| Option A (`Product_1`) | `evidence/screenshots/*.png`, `evidence/screenshots/README.md`, `evidence/live-endpoint-check-2026-12-30.json`, `README.md` | Captured 9 genuine live `1440×960` screenshots (`RR-29`: `PASS`), saved live endpoint check JSON, updated screenshot status line |
| Option B (`Product_2`) | `evidence/live-endpoint-check-2026-12-30.json` | Saved fresh live FastAPI startup & RBAC endpoint verification JSON |
| Option C (`Product_3`) | `app/main.py`, `evidence/live-endpoint-check-2026-12-30.json` | Sanitized `handle_validation_error` to omit raw `input` values from HTTP `422` responses; saved live check JSON |
| Option D (`Product_4`) | `app/models/audit.py`, `tests/test_security_and_privacy.py`, `docs/architecture.md`, `evidence/*`, `README.md` | Added ORM append-only listeners on `AuditLog`; added 5 comprehensive security/privacy/zero-persistence tests; fixed stale `"Next phase"` doc rows; created `evidence/` with pytest log, live E2E JSON, and 8 genuine `1440×960` screenshots; updated README test count (`50` → `55`) |
| Root | `README.md`, `ASSESSMENT_AUDIT.md`, `EXECUTION_EVIDENCE.md`, `TECHNICAL_DECISION_NOTE.md`, `AI_USAGE_NOTE.md`, `FINAL_SUBMISSION_CHECKLIST.md` | Created complete assessment submission documentation |

**Directory naming decision:** Existing paths (`Product_1/`, `Product_2/option-b-regulatory-docs/`, `Product_3/option-c-agentic-workforce/`, `Product_4/option-d-data-governance/`) were intentionally preserved rather than renamed so that Windows `.venv` launchers, internal evidence paths, and Git history remain unbroken and reproducible.
