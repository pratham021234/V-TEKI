# RiskRadar — Prompt 07.1 Final Investigation Workflow Audit & Acceptance

**Project:** `D:\Projects\V-TEKI\Product_1`  
**Audit Date:** 2026-12-27  
**Scope:** Independent verification and targeted correction of Prompt 07 (Investigation Workflow & Case Management).  
**Constraint Compliance:** Prompt 08 was **not** started. Prompt 05 `R01`–`R06` weights/thresholds and Prompt 06 Isolation Forest artifacts/methodology were **not** modified. No Git commits were created. Live seed-42 database `data/riskradar.db` was **not** mutated with test cases.

---

## 1. Scope & Inspected Files

- **Models / Schemas / Service / Routes:** `app/models/case.py`, `app/schemas/case.py`, `app/services/case_service.py`, `app/api/routes/cases.py`, `app/services/audit_service.py`, `app/main.py`
- **UI:** `app/ui/cases.py`, `app/ui/api_client.py`, `app/ui/dashboard.py`, `app/ui/customer_detail.py`, `app/ui/queue.py`
- **Tests & Evidence Scripts:** `tests/unit/test_investigation_cases_prompt07.py`, `scripts/generate_prompt07_evidence.py`
- **Docs (5):** `INVESTIGATION_WORKFLOW.md`, `CASE_LIFECYCLE_AND_DECISIONS.md`, `CASE_EVIDENCE_AND_AUDIT.md`, `CASE_RBAC_AND_PERMISSIONS.md`, `CASE_API_REFERENCE.md`, plus `docs/FINAL_ACCEPTANCE_CHECKLIST.md`
- **Evidence JSONs (all 8 inspected & regenerated):** `evidence/case-{creation,lifecycle,assignment,evidence,decision,sla,rbac-audit,performance}-summary.json`, `evidence/test-results.txt` (UTF-8)
- **Live DB:** `data/riskradar.db` (inspected directly via `sqlite3`)

---

## 2. Summary of Findings (`PASS` / `ISSUE` / `NOT VERIFIED`)

| Area | Status | Audit Finding |
|---|---|---|
| Exhaustive 7×7 lifecycle transition matrix | **PASS** | All **49** `(src, dst)` pairs tested independently; `49/49` matched `ALLOWED_TRANSITIONS`, `0` mismatches. |
| Dual-session optimistic concurrency | **PASS** | Verified with 2 independent SQLAlchemy `Session`s on a real file-backed SQLite DB: first commit bumped `version_number` `1→2`, second stale write raised `ConflictError` (`case_version_conflict`). |
| Cross-customer `DEVICE_ACTIVITY` / `SHARED_DEVICE` evidence | **ISSUE → FIXED** | Previously only checked `db.get(Device, ref) is not None`, allowing `DEV-0001` (owned by `CUST-1059`) onto a `CUST-1001` case. Fixed to require ownership (`Device.customer_id`) or linked `LoginEvent`/`Transaction`; returns `422 unrelated_device_evidence` (`test_46`). |
| Cross-snapshot temporal compatibility on `create_case` | **ISSUE → FIXED** | Previously accepted mismatched `risk_snapshot` (`Sep 30`) + `feature_snapshot` (`Oct 31`). Fixed to validate `as_of` and `feature_snapshot_id` linkage across all supplied assessment refs (`422 incompatible_assessment_snapshots`, `test_47`). |
| Invalid `date_from` / `date_to` / `captured_at` handling | **ISSUE → FIXED** | Previously raised raw `ValueError` (HTTP `500`). Fixed via `_normalize_ts_or_422` returning `422 invalid_timestamp` (`test_48`). |
| Mutations on `CLOSED` cases | **ISSUE → FIXED** | Previously `add_note`, `correct_note`, `add_evidence`, and `record_decision` accepted writes on `CLOSED` cases without reopening. Fixed to reject with `422 case_is_closed` (`test_49`). |
| `EXTERNAL_REFERENCE` unverified marker & metadata sanitization | **ISSUE → FIXED** | Previously merged raw caller `metadata` without `sanitize_dict()` and omitted external-verification disclosure. Fixed (`external_content_verified: false` + `sanitize_dict`, `test_50`). |
| Transaction / audit rollback atomicity | **ISSUE → FIXED** | Initial audit regression `test_51` caught `record_decision` (and `correct_note`) missing explicit `try/except: db.rollback(); raise` after `db.flush()`. Fixed both and confirmed all mutations roll back cleanly on forced audit failure (`test_51` now `PASSED`). |
| Analyst UI exposure of Admin-only controls | **ISSUE → FIXED** | `app/ui/cases.py` previously rendered the Reopen form and `CLOSED`-from-`OPEN` option to Analysts. Fixed to hide Admin-only controls from Analysts with informational captions. |
| Evidence SHA-256 integrity hashes | **PASS** | Independently recomputed canonical SHA-256 for `EVD-000001..000004` in `case-evidence-summary.json`: **4/4 matched**. |
| RBAC & horizontal isolation (3 users) | **PASS** | Verified with `admin`, `analyst`, and `analyst2`: `analyst2` blocked `403` from `analyst`'s assigned case; `analyst` blocked `403` from reopen/reassign/direct-close; denied attempts logged as `authorization_denied`. |
| All 25 HTTP operations across 20 `/api/v1/cases` paths | **PASS** | Exercised end-to-end on isolated FastAPI `TestClient` with `X-Request-ID` propagation (`req-audit-77`). |
| SLA exact boundaries & immutability | **PASS** | `due_at == now` → `AT_RISK (overdue=False)`; `due_at + 1s` → `OVERDUE (overdue=True)`; `due_at - 10m` → `AT_RISK (overdue=False)`; stored `due_at` unchanged after in-memory SLA config mutation (`True`). |
| Live DB preservation & table inventory | **PASS** | Exact **24** user/app tables (`17` prior + `7` new Prompt 07 tables), `0` SQLite internal tables, seed-42 baseline untouched (`300/450/3,000/2,500/40`), `0` leaked test cases. |
| Query efficiency (N+1 check) | **PASS** | `list_cases` measured **`4` `SELECT` queries** for 15–50 cases (`<= 6`, `n_plus_one_detected: false`). |
| Interactive Streamlit UI workflows (`AppTest`) | **PASS (partial automated coverage)** | Verified button clicks (`Customer Investigation` → `Open Full Enterprise Case`, `Investigation Queue` → `Open Case`, empty-form validation error display, Analyst view rendering with `exceptions=0`). Full visual browser click-through remains `NOT VERIFIED` due to unavailable Chrome DevTools remote debugging. |
| `RR-29` PNG screenshots | **NOT VERIFIED** | Pre-existing environment limitation (Chrome remote debugging unavailable); no screenshots fabricated. |

---

## 3. Lifecycle Transition Matrix (Exhaustive 49/49 Test)

Independently tested all 49 `(source, target)` combinations across `OPEN`, `IN_PROGRESS`, `PENDING_INFORMATION`, `ESCALATED`, `PENDING_REVIEW`, `RESOLVED`, `CLOSED`:
- **Matched expected policy:** `49/49` (`0` mismatches).
- **OPEN → RESOLVED:** Rejected (`422 invalid_status_transition`).
- **RESOLVED → IN_PROGRESS via `/transition`:** Rejected; reopen requires `POST /reopen` (Admin + non-empty reason).
- **CLOSED → any via `/transition`:** Rejected; reopen requires `POST /reopen` (Admin + non-empty reason).
- **Failed transitions:** Leave `status`, `version_number`, and `investigation_case_status_history` unchanged.
- **Decisions:** `CONFIRMED_FRAUD` rejected; resolution requires human decision with `findings`, `rationale`, and `supporting_evidence_references` or `no_evidence_reason`; closure requires decision + `closure_outcome` + `closure_summary`; prior decisions preserved append-only.

---

## 4. Exact Database Inventory (Resolved Table Count)

Direct `sqlite_master` query on `data/riskradar.db`:
- **Total user/app tables:** **`24`** (`sqlite_internal = []`).
- **Prior tables (`17`):** `anomaly_models`, `anomaly_results`, `audit_logs`, `customers`, `devices`, `feature_snapshots`, `ingestion_runs`, `investigation_history`, `investigations`, `login_events`, `quarantine_records`, `reviewed_outcomes`, `risk_reasons`, `risk_snapshots`, `schema_metadata`, `transactions`, `users`.
- **Prompt 07 tables (`7`):** `investigation_cases`, `investigation_case_notes`, `investigation_case_note_revisions`, `investigation_case_evidence`, `investigation_case_assignments`, `investigation_case_status_history`, `investigation_case_decisions`.
- **Live row counts (unchanged):** `customers=300`, `devices=450`, `login_events=3,000`, `transactions=2,500`, `reviewed_outcomes=40`, `ingestion_runs=2`, `quarantine_records=131`, `feature_snapshots=1,500`, `risk_snapshots=1,800`, `anomaly_models=1`, `anomaly_results=288`, `investigations=0`, `investigation_cases=0`.
- **Foreign keys:** Raw `sqlite3` defaults to `0` per connection; SQLAlchemy's connect event listener enforces `PRAGMA foreign_keys=1` on every app/test connection.

---

## 5. Interactive API Matrix & Streamlit Results

- **Isolated FastAPI 25-operation matrix:** All 25 operations verified (`POST /cases` `201`, `GET /cases?date_from=bad` `422`, `GET /cases/{id}` horizontal `a2` `403`, `PATCH` `200`, `POST/GET /notes` `201/200`, `POST /notes/{id}/corrections` `201`, `POST/GET /evidence` `201/200`, `GET /evidence/{id}` `200`, `POST/GET /decisions` `201/200`, `POST /transition` (`IN_PROGRESS`/`RESOLVED`/`CLOSED`) `200`, `POST /reopen` (Analyst `403`, Admin `200`), `POST /assign` `200`, `GET /assignments` `200`, `POST /unassign` `200`, `GET /timeline` `200`, `GET /dashboard/summary` `200`, `GET /sla/summary` `200`, `GET /workload` `200`, `GET /queues/{my,unassigned,team}` `200`, `GET /users` `200`, `X-Request-ID` echoed).
- **Streamlit interactive `AppTest` checks against live `:8000`:**
  - `Customer Investigation` → clicked `Open Full Enterprise Case` → `active_page='Case Management'`, `prefill_cust='CUST-1001'`, `exceptions=0`.
  - `Investigation Queue` → clicked `Open Case` → `active_page='Case Management'`, `prefill_source='RISK_QUEUE'`, `prefill_cust='CUST-1001'`, `exceptions=0`.
  - `Case Management` (Analyst) → rendered cleanly (`exceptions=0, errors=0`); submitting empty create form displayed live validation error (`errors=2, exceptions=0`); Admin-only Reopen and direct-close controls hidden from Analyst.

---

## 6. Test Scenario Mapping (45 Required + 7 Audit Regressions = 45 Functions / 52+ Scenarios)

All 45 numbered Prompt 07 scenarios map directly to `tests/unit/test_investigation_cases_prompt07.py`:
- Creation (`1–9`): `test_01` through `test_09` (all individual functions, meaningful DB/exception assertions).
- Lifecycle (`10–16`): `test_10` through `test_16` (plus exhaustive 49/49 matrix verified in audit script).
- Assignment (`17–21`): `test_17`, `test_18`, `test_19_20` (reassignment + 3-row history check), `test_21`.
- Notes & Evidence (`22–28`): `test_22_23` (add + blank rejection), `test_24`, `test_25`, `test_26`, `test_27`, `test_28`.
- Decisions (`29–33`): `test_29_30` (valid + 2-row history retained), `test_31`, `test_32`, `test_33`.
- Access & Audit (`34–38`): `test_34_35_36` (3 users + live API + queues/dashboard/workload/SLA), `test_37` (12+ `CASE_*` audit actions asserted), `test_38`.
- Data & Performance (`39–45`): `test_39_40`, `test_41`, `test_42_43`, `test_44`, `test_45`.
- **New Prompt 07.1 regression tests (`test_46`–`test_52`):**
  - `test_46_cross_customer_device_evidence_rejected`
  - `test_47_mismatched_assessment_snapshot_cutoffs_rejected`
  - `test_48_invalid_date_filters_and_captured_at_return_422`
  - `test_49_closed_case_blocks_notes_evidence_decisions_until_reopened`
  - `test_50_external_evidence_marked_unverified_and_metadata_sanitized`
  - `test_51_audit_failure_rolls_back_all_case_mutations`
  - `test_52_dual_session_optimistic_concurrency_on_file_db`

---

## 7. Full Regression Test Suite Results

Saved cleanly in UTF-8 to `evidence/test-results.txt`:
- **Command:** `.venv\Scripts\python.exe -m pytest -v --tb=short`
- **Result:** **`131 passed, 0 failed, 0 skipped, 1 warning in 294.09s (0:04:54)`**
- **Warning (pre-existing third-party):** `starlette/testclient.py:40: DeprecationWarning: The anyio.abc.BlockingPortal alias is deprecated...`

---

## 8. Evidence Verification & Regeneration

Regenerated cleanly via `.venv\Scripts\python.exe scripts\generate_prompt07_evidence.py` (`exit code 0`, isolated temp DB, `select_q=4`, `audit_count=14`, `actions=11`, zero production DB mutation). All 8 JSONs verified present with realistic dynamic timestamps, hashes, and IDs.

---

## 9. Corrections Made

1. **`app/services/case_service.py`:**
   - Added `_normalize_ts_or_422` (used on `date_from`, `date_to`, `captured_at`, `_parse_utc`).
   - Enforced device-to-customer ownership check on `DEVICE_ACTIVITY` and `SHARED_DEVICE` evidence (`unrelated_device_evidence`).
   - Added `EXTERNAL_REFERENCE` unverified marker and `sanitize_dict()` on user-supplied evidence `metadata`.
   - Added cross-snapshot `as_of` and `feature_snapshot_id` linkage validation in `create_case` (`incompatible_assessment_snapshots`).
   - Blocked `add_note`, `correct_note`, `add_evidence`, and `record_decision` on `CLOSED` cases (`case_is_closed`).
   - Wrapped `update_case`, `transition_case_status`, `reopen_case`, `assign_case`, `unassign_case`, `add_note`, `correct_note`, `add_evidence`, and `record_decision` in `try/except Exception: db.rollback(); raise`.
2. **`app/ui/cases.py`:** Hidden Admin-only `Controlled Reopen` form and `CLOSED`-from-`OPEN` dropdown choice from Analysts.
3. **`tests/unit/test_investigation_cases_prompt07.py`:** Added 7 targeted audit regression tests (`test_46`–`test_52`).
4. **Live server:** Restarted FastAPI on port `8000` with final patched code.

---

## 10. Remaining Limitations & `RR-29` Status

- SLA uses elapsed calendar hours (UTC) without a regional holiday calendar.
- No arbitrary binary file uploads (structured DB references + unverified external metadata only).
- `RR-29` PNG screenshots remain **`Partial`** (Chrome DevTools remote debugging unavailable in this environment).
- Pre-existing `starlette`/`anyio` `BlockingPortal` `DeprecationWarning`.
- `seeded_env` fixture is function-scoped (full 131-test suite takes ~4m54s).

---

## 11. Final Recommendation

**`ACCEPT` Prompt 07** (with documented limitations).

All 7 audit defects discovered during independent testing were fixed, covered by targeted regression tests (`test_46`–`test_52`), verified against the live server and isolated 25-operation API matrix, and passed the full regression suite (`131 passed, 0 failed`).

Awaiting approval before proceeding to Prompt 08.
