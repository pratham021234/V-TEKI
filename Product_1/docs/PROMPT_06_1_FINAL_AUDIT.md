# RiskRadar — Prompt 06.1 Final Isolation Forest Correctness Audit

**Project:** `D:\Projects\V-TEKI\Product_1`  
**Audit Date:** 2026-12-27  
**Scope:** Independent correctness, mathematical, temporal, security, RBAC, and evidence audit of Prompt 06 (Isolation Forest Anomaly Detection & Model Comparison).  
**Constraint Compliance:** Prompt 07 was **not** started. Prompt 05 rule-scoring weights and thresholds (`R01`–`R06`) were **not** modified. No Git commits were created. No metrics, test outputs, or screenshots were fabricated.

---

## 1. Audit Scope & Inspected Files

- **Backend code:**
  - `app/services/anomaly_service.py`
  - `app/models/anomaly.py`
  - `app/schemas/anomaly.py`
  - `app/api/routes/anomaly.py`
  - `app/api/dependencies.py`
  - `app/core/constants.py`
  - `app/core/exceptions.py`
  - `app/main.py`
  - `app/services/feature_service.py`
  - `app/models/login_event.py`, `app/models/transaction.py`, `app/models/reviewed_outcome.py`
- **Frontend UI:**
  - `app/ui/model_comparison.py`
- **Documentation:**
  - `docs/ANOMALY_DETECTION_METHODOLOGY.md`
  - `docs/ISOLATION_FOREST_FEATURES.md`
  - `docs/MODEL_COMPARISON_METHODOLOGY.md`
  - `docs/ANOMALY_LIMITATIONS.md`
- **Tests & scripts:**
  - `tests/unit/test_anomaly_prompt06.py`
  - `scripts/generate_prompt06_evidence.py`
- **Persisted state & artifacts:**
  - `data/riskradar.db` (all 17 tables inspected read-only)
  - `data/models/isolation-forest-v1.0.joblib` (`1,614,964` bytes, SHA-256 verified)
- **Evidence JSONs (all 8 inspected):**
  - `evidence/anomaly-training-summary.json`
  - `evidence/anomaly-model-metadata.json`
  - `evidence/anomaly-score-samples.json`
  - `evidence/anomaly-ranking-summary.json`
  - `evidence/model-comparison-summary.json`
  - `evidence/model-disagreement-analysis.json`
  - `evidence/anomaly-temporal-check.json`
  - `evidence/anomaly-performance.json`
  - `evidence/test-results.txt` (refreshed UTF-8)

---

## 2. Summary of Findings (`PASS` / `ISSUE` / `NOT VERIFIED`)

| Area | Status | Summary |
|---|---|---|
| Anomaly score direction & scaling math | **PASS** | `inverted = -decision_function(X_scaled)` min-max scaled against training reference bounds `[-0.284091, +0.101793]` and clipped to `[0, 100]`. Higher displayed score consistently means more anomalous (`max_raw_decision_diff = 0.00e+00`). |
| Flag thresholding (`15` vs `288`, `contamination=0.05`) | **PASS** | `iso.offset_ == -0.63447950 == np.percentile(score_samples, 5.0)`. Exactly `15` points fall strictly below `offset_` (`raw_decision_score < 0`), explaining `15` flagged (5.21%) vs `0.05 * 288 = 14.4`. |
| Feature selection & leakage exclusions | **PASS** | Only 10 ordered numeric behavioral features enter the model (`if-features-v1.0`). No customer/device IDs, risk scores/bands, investigation statuses, or reviewed outcomes are used. |
| Missing/invalid feature handling | **PASS** | `no_activity` snapshots (12) are excluded cleanly; missing keys, `None`, strings, `NaN`, and `inf` raise `ValidationFailedError` instead of coercing to `0`. |
| Training/evaluation separation | **PASS (documented limitation)** | Explicitly assessed as **in-sample descriptive ranking** (trained and ranked on the same 288 active customers at `2026-10-31T23:59:59Z`). Not claimed as out-of-sample validation. |
| Standalone single-customer rank/percentile | **ISSUE → FIXED** | `score_customer_anomaly` previously hardcoded `anomaly_rank=1` and `percentile=score`. Fixed to compute empirical rank/percentile against the persisted cohort (`as_of` first, else `training_cutoff`). |
| Read-only comparison RBAC isolation | **ISSUE → FIXED** | `GET /api/v1/anomaly/comparison` previously called `score_batch_anomaly` when `anom_rows` was empty (DB write under Analyst GET). Fixed to raise `422 missing_anomaly_results` cleanly. |
| Comparison default `rule_method_version` mixing risk | **ISSUE → FIXED** | Previously queried all `RiskSnapshot` versions at `as_of` ordered by `id.asc()`. Fixed to resolve and filter to a single consistent `method_version` (`risk-rules-v1.0-p05` on current live DB). |
| Training artifact atomicity & overwrite guard | **ISSUE → FIXED** | Previously wrote `.joblib` before DB commit with no rollback unlink and no overwrite refusal. Fixed with `model_artifact_exists` (`409`) check and `try/except` unlink cleanup on DB failure. |
| Test / script isolation from live `data/models/` | **ISSUE → FIXED** | `tests/unit/test_anomaly_prompt06.py` and `generate_prompt06_evidence.py` previously wrote directly into live `data/models/` (leaving `isolation-forest-v1.0_rev2.joblib`). Fixed with `tmp_path` isolation + removed stray file. |
| Drive-relative filename validation (`C:evil.joblib`) | **ISSUE → FIXED** | `_safe_artifact_path` now rejects empty strings and `":"` in addition to `/`, `\`, and `..`. |
| DB-backed future-event temporal challenge | **ISSUE (gap) → FIXED & PASS** | Original test/evidence only checked reviewed-outcome label flips. Added true DB-backed future-event insertion test and refreshed `evidence/anomaly-temporal-check.json` (`PASS`). |
| Model comparison math recomputation | **PASS** | Independently recomputed from `risk_snapshots` (`risk-rules-v1.0-p05`) and `anomaly_results` (`isolation-forest-v1.0`): all 9 headline metrics matched identically. |
| Artifact security, checksum & restart persistence | **PASS** | SHA-256 matches DB (`0b78f618e128bb76...`), fresh SQLAlchemy engine loads artifact cleanly, checksum mismatch returns `model_artifact_corrupt`, missing file returns `model_artifact_missing`, path escapes return `invalid_artifact_path`. |
| RBAC, API error codes & audit logging | **PASS** | Admin `200`, Analyst `403` on writes (9 `authorization_denied` audit rows persisted), Analyst `200` on reads, `401` unauth, `404` unknown customer/model, `422` invalid timestamps/unassessed/incompatible snapshots. |
| Live `RR-29` browser PNG screenshots | **NOT VERIFIED** | Pre-existing environment limitation (Chrome DevTools remote debugging unavailable). Unchanged in this audit; no screenshots fabricated. |

---

## 3. Exact Anomaly-Score & Flag Semantics

Verified directly against `data/models/isolation-forest-v1.0.joblib` and `app/services/anomaly_service.py`:

- **Estimator parameters:** `IsolationForest(n_estimators=200, contamination=0.05, random_state=42)`, `max_samples_=256`, `n_features_in_=10`.
- **Preprocessing (`standard-scaler-v1.0`):** `StandardScaler` fit strictly on the 288 training rows:
  - `mean = [0.9201, 1.2222, 0.0972, 1.4201, 0.1111, 0.3507, 186343.75, 0.2153, 0.3993, 19.0972]`
  - `scale = [2.1141, 2.8794, 0.2963, 0.8126, 0.3747, 0.9853, 506583.6382, 0.9403, 0.9702, 3.9683]`
- **Raw `score_samples(X_scaled)`:** ranges `[-0.73627226, -0.35038833]` (more negative = shorter path = more anomalous).
- **Raw `decision_function(X_scaled)`:** equals `score_samples - offset_`, ranges `[-0.101793, +0.284091]`. Negative values indicate anomalies under `predict() == -1`.
- **Displayed `anomaly_score` (0–100):** `clip(100 * ((-raw_decision) - score_min_ref) / (score_max_ref - score_min_ref), 0, 100)` where `score_min_ref = -0.28409117208742696` and `score_max_ref = +0.1017927601477494`. Higher score = **more anomalous**. `CUST-1002` (`raw_decision = -0.101793`) maps to `100.00` (Rank `#1`); `CUST-1295/1298/1299` (`raw_decision = +0.284091`) map to `0.00` (Ranks `#286–#288`). Scores are monotonically non-increasing by rank (`True`).
- **Why 15 flagged instead of 14.4 (`0.05 × 288`):** `iso.offset_ = -0.63447950` equals `np.percentile(score_samples, 5.0)` (linear interpolation index `0.05 × 287 = 14.35`, strictly between sorted positions 15 and 16):
  - Position 15 (`CUST-1044`): `score_samples = -0.63476418`, `raw_dec = -0.00028467`, `pred = -1`, `anomaly_score = 73.69`
  - Position 16 (`CUST-1014`): `score_samples = -0.63395082`, `raw_dec = +0.00052868`, `pred = +1`, `anomaly_score = 73.48`
  - Exact count with `score_samples < offset_` (`raw_dec < 0`, `pred == -1`): **`15`**.
- **Exact parity with persisted DB rows:** `max_raw_decision_diff = 0.00e+00`, `flag_mismatches = 0`.
- **Non-probability label:** Every API model/result response, UI screen, and methodology doc explicitly states: *"Anomaly score = relative statistical unusualness under the fitted model. It is NOT a probability of fraud."*

---

## 4. Training / Inference Population & In-Sample Assessment

- **Training population (`training_cutoff = 2026-10-31T23:59:59Z`):** `288` active `FeatureSnapshot` records (`features-v1.0`). The `12` `no_activity` customers (`CUST-1094` through `CUST-1105`) are excluded cleanly from both training and inference.
- **Single fitted model:** One `IsolationForest` + `StandardScaler` bundle (`isolation-forest-v1.0`) is fitted once for the cutoff and reused for inference.
- **Excluded fields:** `customer_id`, `device_id`, `risk_score`, `risk_band`, `investigation_status`, and `reviewed_outcomes` never enter preprocessing or fitting.
- **Critical methodological disclosure (in-sample evaluation):**
  The **exact same 288 customer feature snapshots** at `2026-10-31T23:59:59Z` were used to fit `isolation-forest-v1.0` AND to produce the reported anomaly rankings and model comparison metrics. Therefore, the Prompt 06 comparison results are an **in-sample descriptive ranking and paradigm comparison**, **NOT** out-of-sample or independent validation performance. Do not interpret them as generalization accuracy, recall, or fraud-detection rate.

---

## 5. Temporal Boundary & DB-Backed Leakage Challenge

Executed on isolated temporary SQLite DBs and isolated model directories (`scripts`/inline verification + `tests/unit/test_anomaly_prompt06.py`), recorded in `evidence/anomaly-temporal-check.json`:

1. **Reviewed-outcome label-flip invariance (`2026-10-31T23:59:59Z`):**
   - Flipped all 40 `reviewed_outcomes` rows to `confirmed_fraud` and retrained.
   - `score_min_ref`: `-0.28409117208742696` → `-0.28409117208742696`
   - `score_max_ref`: `0.1017927601477494` → `0.1017927601477494`
   - **Result:** `PASS`
2. **DB-backed future-event insertion challenge (`CUST-1079`):**
   - Trained and batch-scored at `historical_as_of = 2026-10-15T23:59:59Z`.
   - Initial historical result (`feature_snapshot_id=79`): `anomaly_score = 1.05`, `raw_decision_score = +0.254427`, `anomaly_rank = 218`, `anomaly_flag = false`.
   - Inserted strictly future events (`2026-10-16T01:00Z–01:33Z`): 6 failed logins + 4 successful top-ups of `900,000 IDR` each + 1 future `ReviewedOutcome` (`confirmed_fraud` at `2026-11-20T00:00:00Z`).
   - Recomputed historical (`2026-10-15T23:59:59Z`): `idempotent_reused = true`, `anomaly_score = 1.05`, `raw_decision_score = +0.254427`, `anomaly_rank = 218`, `anomaly_flag = false` (**unchanged**).
   - Scored later cutoff (`2026-10-16T03:00:00Z`, `feature_snapshot_id=301`) with the same persisted model artifact: `anomaly_score = 94.49`, `raw_decision_score = -0.159539`, `anomaly_rank = 5`, `percentile = 98.61`, `anomaly_flag = true`.
   - Historical row verified untouched afterwards (`1.05`, rank `218`).
   - **Result:** `PASS`

---

## 6. Independently Recomputed Model Comparison Metrics

Recomputed independently from `risk_snapshots` (`method_version = 'risk-rules-v1.0-p05'`) and `anomaly_results` (`model_version = 'isolation-forest-v1.0'`) at `as_of = 2026-10-31T23:59:59Z`:

| Metric | Prompt 06 Evidence | Independent Recomputation | Match |
|---|---:|---:|---|
| Eligible population | 288 | 288 (`common_ids`, 0 duplicates) | **PASS** |
| Top-20 rule cutoff tie-break | — | `#19 CUST-1030 (35)`, `#20 CUST-1033 (35)`, `#21 CUST-1036 (35)` | Deterministic (`customer_id ASC`) |
| Top-20 anomaly cutoff tie-break | — | `#19 CUST-1049 (68.09)`, `#20 CUST-1050 (68.09)`, `#21 CUST-1051 (68.09)` | Deterministic (`customer_id ASC`) |
| Top-20 intersection | 15 | 15 | **PASS** |
| Top-20 union | 25 | 25 | **PASS** |
| Overlap (`intersection / union * 100`) | 60.0% | 60.0% | **PASS** |
| Spearman correlation (norm score) | 0.6093 | 0.6093 (`p = 1.165609e-30`) | **PASS** |
| Spearman correlation (`-raw_decision`) | — | 0.6093 (`p = 1.165609e-30`) | **PASS** |
| Agreement (`rule>=30` & `(flag OR score>=55)`) | 26 | 26 | **PASS** |
| Rule-only | 9 | 9 | **PASS** |
| Anomaly-only | 15 | 15 | **PASS** |
| Neither | 238 | 238 | **PASS** |
| Group sum check | 288 | 288 (mutually exclusive & exhaustive) | **PASS** |

- **Additional nuance disclosed:** The comparison table's `agreement_group` uses `anomaly_flag == True OR anomaly_score >= 55.0` (41 customers flagged under that presentation heuristic, where `min(anomaly_score | flag==True) = 73.69`). If restricted purely to the Isolation Forest `contamination=0.05` flag (`15` customers), the groups are: `agreement: 14`, `rule_only: 21`, `anomaly_only: 1`, `neither: 252` (sum `288`). Both use the same 288-customer population; `55.0` is an analyst-exploration heuristic rather than an estimator-derived threshold.
- **Score distribution quantiles (`N = 288`):**
  - `anomaly_score`: `min=0.00`, `p25=3.10`, `p50=12.87`, `p75=36.74`, `p95=73.62`, `max=100.00`
  - `rule_score`: `min=0`, `p25=0.00`, `p50=0.00`, `p75=0.00`, `p95=41.50`, `max=100`
- **Feature snapshot reference integrity:** `0` mismatches across all 288 persisted `anomaly_results`.

---

## 7. Artifact Integrity & Security Verification

- Controlled directory: `data/models/` (gitignored). Currently contains **only** `isolation-forest-v1.0.joblib` (`1,614,964` bytes).
- Live SHA-256 checksum matches `anomaly_models.artifact_sha256` (`0b78f618e128bb766260568677d39c4466bf5e91169c58e63f3a90b72b2b3dae`).
- Fresh SQLAlchemy engine restart loads bundle cleanly (`keys=9`, `model_version=isolation-forest-v1.0`).
- Controlled checksum-mismatch check rejected cleanly (`ConflictError`, `model_artifact_corrupt`).
- Controlled missing-artifact check rejected cleanly (`NotFoundError`, `model_artifact_missing`).
- Path traversal checks rejected cleanly (`invalid_artifact_path`): `../secret.joblib`, `..\secret.joblib`, `sub/model.joblib`, `/abs/model.joblib`, `C:/Windows/win.ini`, `C:evil.joblib`, `""`.
- Overwrite guard (`model_artifact_exists`) and DB-failure rollback artifact cleanup added to `train_anomaly_model`.

---

## 8. RBAC, API, Audit & Batch Verification

Verified against the live FastAPI server (`http://127.0.0.1:8000`) with real Admin and Analyst JWT tokens:

- `[401]` Unauthenticated `GET /api/v1/anomaly/models`
- `[200]` Analyst `GET /api/v1/anomaly/models`, `/queue`, `/CUST-1001/explanation`, `/CUST-1001/history`, `/comparison`
- `[200]` Analyst `GET /api/v1/anomaly/comparison?as_of=2026-10-31T23:59:59Z&top_k=20` (default resolves cleanly to single version `risk-rules-v1.0-p05`, `15/25/60.0%/0.6093`)
- `[422]` Analyst `GET /api/v1/anomaly/comparison?as_of=2026-10-14T23:59:59Z` (`missing_anomaly_results` — strictly read-only, no auto-batch DB mutation)
- `[403]` Analyst `POST /api/v1/anomaly/train`, `/score`, `/score/batch` (all audited as `authorization_denied`, `9` rows in `audit_logs`)
- `[200]` Admin `POST /api/v1/anomaly/train` (`idempotent_reused=True`), `/score`, `/score/batch` (`customers_scored=288`, `idempotent_reused=288`)
- `[404]` Unknown customer (`NO-SUCH-CUST`) and unknown model (`no-such-model`)
- `[422]` Invalid timestamps on `/queue`, `/train`, `/comparison`; incompatible snapshot (`2026-09-02T00:00:00Z`); unassessed customer (`CUST-1094`)
- **Batch query efficiency:** Measured `3` `SELECT` queries for 288-customer batch inference (`evidence/anomaly-performance.json`, `183.47 ms` first run / `164.91 ms` idempotent repeat); test enforces `< 15` `SELECT`s.

---

## 9. Test Suite Results

Full regression suite executed via `.venv\Scripts\python.exe -m pytest -v --tb=short` and saved in UTF-8 to `evidence/test-results.txt`:

- **Result:** `86 passed, 0 failed, 0 skipped, 1 warning in 92.70s`
- **Warning (pre-existing third-party deprecation):** `starlette/testclient.py:40: DeprecationWarning: The anyio.abc.BlockingPortal alias is deprecated, use anyio.from_thread.BlockingPortal instead.`
- **New/expanded tests in `tests/unit/test_anomaly_prompt06.py`:**
  - `test_missing_artifact_and_nonfinite_and_drive_path_rejected` (`PASSED`)
  - `test_db_backed_temporal_challenge_and_readonly_comparison` (`PASSED`)
  - Autouse fixture `_isolate_model_artifact_dir` prevents tests from touching `data/models/` (verified post-run: only `isolation-forest-v1.0.joblib` remains with unchanged timestamp and SHA-256).

---

## 10. Corrections Made During Audit

1. **`app/services/anomaly_service.py`:**
   - `_safe_artifact_path`: added rejection for empty filenames and `":"` (drive-relative Windows paths).
   - `train_anomaly_model`: added `status == "active"`, `feature_set_version`, and `preprocessing_version` to idempotency lookup; added `model_artifact_exists` (`409`) overwrite guard; added `try/except` rollback + unlink cleanup if DB persistence fails after `joblib.dump`.
   - `score_customer_anomaly`: replaced hardcoded `anomaly_rank=1, percentile=score` with empirical cohort ranking against persisted `AnomalyResult` rows (`as_of` first, else `training_cutoff`).
   - `compare_persisted_models`: removed silent DB-mutating auto-call to `score_batch_anomaly` on GET (now returns `422 missing_anomaly_results`); resolved a single consistent `rule_method_version` so multiple risk versions cannot mix across customers.
2. **`tests/unit/test_anomaly_prompt06.py`:**
   - Added autouse `_isolate_model_artifact_dir` (`tmp_path`) fixture.
   - Added `test_missing_artifact_and_nonfinite_and_drive_path_rejected`.
   - Added `test_db_backed_temporal_challenge_and_readonly_comparison`.
3. **`scripts/generate_prompt06_evidence.py`:**
   - Isolated `MODEL_ARTIFACT_DIR` to a temp directory during the temporal challenge run so live `data/models/` is never written.
4. **Workspace & Evidence:**
   - Removed stray `data/models/isolation-forest-v1.0_rev2.joblib` created by pre-audit test runs.
   - Refreshed `evidence/anomaly-temporal-check.json` with the full DB-backed future-event challenge results.
   - Refreshed `evidence/test-results.txt` in UTF-8 (`86 passed, 1 warning`).
   - Restarted live FastAPI server on port `8000` with patched code and verified live responses.

---

## 11. Remaining Limitations (Stated Honestly)

1. **In-sample evaluation only:** `isolation-forest-v1.0` was fitted and evaluated on the same 288 active customers (`2026-10-31T23:59:59Z`). No out-of-sample or independent ground-truth validation performance is claimed.
2. **Synthetic dataset (`seed=42`):** Results reflect engineered digital-wallet patterns, not live production fraud distributions.
3. **Presentation threshold (`55.0`) in `agreement_group`:** Combining `anomaly_flag == True` (`15` flagged) with `anomaly_score >= 55.0` (`41` total) is an analyst-exploration heuristic rather than an estimator-derived contamination cutoff.
4. **Non-causal z-score context:** Feature deviations accompanying anomaly results are descriptive context, not causal explanations of tree isolation paths.
5. **No PNG browser screenshots (`RR-29`):** Chrome remote debugging remains unavailable in this environment; `RR-29` stays honestly marked `Partial`.
6. **Non-blocking deprecation warning:** Pre-existing `starlette`/`anyio` `BlockingPortal` `DeprecationWarning`.

---

## 12. Final Recommendation

**`ACCEPT` Prompt 06** (with the documented methodological limitations above — notably in-sample descriptive evaluation, synthetic data, heuristic `55.0` comparison threshold, and uncaptured `RR-29` screenshots).

All discovered implementation, RBAC, atomicity, ranking, test-isolation, and temporal-challenge issues have been fixed, regression-tested (`86 passed, 0 failed`), and verified against the live server and database.

Awaiting approval before proceeding to Prompt 07.
