# RiskRadar Testing & Validation Strategy

## Test Suite Architecture (`pytest.ini`: `testpaths = tests`)

| Category | Test Files | Coverage Scope |
| --- | --- | --- |
| Foundation & Data | `tests/unit/test_foundation.py`, `test_data_generation_and_quality.py`, `test_normalization.py`, `test_validation.py` | Config, DB schema/FK enforcement, seed determinism, casing/whitespace/UTC normalization, ISO-4217 currency, validation |
| Ingestion & Persistence | `tests/integration/test_ingestion_prompt03.py`, `test_database_persistence.py` | Dependency order, `6,290` baseline inserts, `131` quarantine, savepoint rollback, restart persistence |
| Challenge Tests | `tests/challenge/test_duplicates.py`, `test_missing_identifiers.py`, `test_temporal_leakage.py`, `test_unknown_customer.py`, `test_failure_cases.py` | Duplicate skips, missing IDs, strict `< as_of` leakage, unknown IDs (`404`), malformed/empty inputs |
| Features & Scoring | `tests/unit/test_feature_prompt04.py`, `test_risk_scoring_prompt05.py`, `test_risk_scoring_prompt05_1.py` | All 12 features, Decimal precision, `R01`–`R06` exact/below thresholds, `R06`/legacy safeguards, assessment status, idempotency, N+1 |
| Anomaly Detection | `tests/unit/test_anomaly_prompt06.py` | `if-features-v1.0` exclusions, missing/NaN/inf rejection, path traversal, checksum mismatch, DB-backed future-event temporal isolation, read-only comparison |
| Case Management | `tests/unit/test_investigation_cases_prompt07.py` | 52 scenarios (`test_01`–`test_52`): creation, dup override, 7-state lifecycle, reopen RBAC, dual-session concurrency, device ownership, mixed snapshots, `CLOSED` immutability, rollback atomicity, SLA |
| Analytics, API & UI | `tests/unit/test_executive_analytics_prompt08.py`, `tests/integration/test_dashboard_api_prompt08.py`, `test_dashboard_ui_prompt08.py`, `test_investigations.py`, `test_risk_api.py`, `test_security_rbac.py` | Independent KPI math, unassessed separation, trend dedup, dual SLA + sub-second boundary, RBAC scoping, `AppTest` interactions |

## Exact Verification Command

```cmd
.venv\Scripts\python.exe -m pytest -v --tb=short
```

## Latest Complete Executed Result

Saved verbatim in UTF-8 at [`../evidence/test-results.txt`](../evidence/test-results.txt) (and mirrored in [`../evidence/prompt08/test-results.txt`](../evidence/prompt08/test-results.txt)):

- **Collected:** `140`
- **Passed:** `140`
- **Failed:** `0`
- **Skipped:** `0`
- **Errors:** `0`
- **Warnings:** `1` (pre-existing third-party `starlette/testclient.py:40` `anyio.abc.BlockingPortal` `DeprecationWarning`)
- **Duration:** `521.18s (0:08:41)`

*(Coverage percentage is not claimed because `--cov` was not run in the final submission command.)*

## Additional Executed Verification

- **Exhaustive 7×7 Case Lifecycle Matrix:** `49/49` transition pairs matched policy (`docs/PROMPT_07_1_FINAL_AUDIT.md`).
- **Live FastAPI + 9-Page Streamlit `AppTest`:** All `9/9` screens rendered cleanly against `http://127.0.0.1:8000` with `exceptions=0, errors=0` (`evidence/prompt08/dashboard-interaction-results.json`).
- **Isolated E2E Workflows A–G:** Verified clean directory, seed-42 regen, fresh DB, double ingestion, features, risk scoring, Isolation Forest comparison, full case closure, and restart persistence (`evidence/final-environment-report.json`).
