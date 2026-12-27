# RiskRadar — Final Execution Report

**Generated:** 2026-12-27T06:03:45Z  
**Environment:** Windows (`win32`), Python `3.11.6`, existing `.venv`  
**Source JSON:** `evidence/final-environment-report.json` (isolated clean directory & fresh SQLite DB)

## 1. Synthetic Data (`seed=42`)
- **Customers generated:** `300` (raw CSV incl. injected issues: `302`)
- **Devices generated:** `450` (raw CSV: `456`)
- **Login events generated:** `3,000` (raw CSV: `3,101`)
- **Transactions generated:** `2,500` (raw CSV: `2,605`)
- **Reviewed outcomes generated:** `40` (raw CSV: `42`, strictly post-period Nov 2026)
- **Determinism:** Repeated `--seed 42` byte-for-byte identical (`customers.csv` SHA-256 `600995f6055e88925847be26d422b699059e99c37c7f80f17ec2e400f71b4188`); `--seed 99` differs (`true`).

## 2. Ingestion & Data Quality
- **Total raw rows processed:** `6,506`
- **Valid records inserted (Run 1):** `6,290` (`300 / 450 / 3,000 / 2,500 / 40`)
- **Normalized records:** `146`
- **Duplicate records skipped:** `85`
- **Quarantined records:** `131`
- **Idempotency (Run 2):** `0` new inserts, `0` new quarantine rows.

## 3. Point-in-Time Features & Risk Assessment (`as_of = 2026-10-31T23:59:59Z`)
- **Total customers:** `300`
- **Assessed customers:** `288`
- **Unassessed customers (`no_activity`):** `12` (never counted as `low`)
- **Risk distribution:** `low: 253`, `medium: 21`, `high: 4`, `critical: 10`, `unassessed: 12` (`sum = 300`)
- **Method version:** `risk-rules-v1.0` / `risk-rules-v1.0-p05` (`R01`–`R06`, 0–100 integer cap; shared device alone = `0`, `legacy_blocked` alone = `0`).

## 4. Anomaly Detection & Model Comparison (`isolation-forest-v1.0`)
- **Availability:** Available (`data/models/isolation-forest-v1.0.joblib`, SHA-256 `0b78f618e128bb766260568677d39c4466bf5e91169c58e63f3a90b72b2b3dae`)
- **Training / inference population:** `288` active customers (`12` `no_activity` excluded)
- **Flagged anomalies (`predict == -1`):** `15` (5.21%, matching `offset_ = p05`)
- **Top-20 overlap:** `15 / 25 union` (**`60.0%`**), Spearman rank correlation **`0.6093`**
- **Disagreement groups (`rule>=30` & `(flag OR score>=55)`):** `agreement: 26`, `rule_only: 9`, `anomaly_only: 15`, `neither: 238`
- **Evaluation disclosure:** **In-sample descriptive ranking** (fitted and ranked on the same 288 active customers; not out-of-sample validation).

## 5. End-to-End Investigation Workflow (Isolated DB)
- **Demo case reference:** `RR-CASE-000001` (`CUST-1001`, synthetic)
- **Lifecycle:** `OPEN` → `IN_PROGRESS` → `RESOLVED` → `CLOSED`
- **Evidence & notes:** Note added, transaction evidence verified & attached, SHA-256 hash recorded.
- **Human decision:** `SUSPICIOUS_ACTIVITY_IDENTIFIED` (`decision_origin: HUMAN_ANALYST`)
- **Timeline events recorded:** `10`

## 6. Automated Tests
- **Command:** `.venv\Scripts\python.exe -m pytest -v --tb=short`
- **Result (`evidence/test-results.txt`, UTF-8):** `140` collected, **`140 passed, 0 failed, 0 skipped, 0 errors, 1 warning`** in `521.18s (0:08:41)`.
- **Warning:** Pre-existing third-party `starlette`/`anyio` `BlockingPortal` `DeprecationWarning`.
- *(No Python source files were modified in Prompt 09 after this complete run.)*

## 7. Persistence & Live DB Integrity
- Fresh SQLAlchemy engine restart verified `300` customers, `2,500` transactions, and `300` risk snapshots persisted cleanly in isolated DB.
- Live `data/riskradar.db` remained untouched: `300` customers, `450` devices, `3,000` logins, `2,500` transactions, `40` reviewed outcomes, `2` ingestion runs, `131` quarantined, `1,500` feature snapshots, `1,800` risk snapshots, `278` risk reasons, `1` anomaly model, `288` anomaly results, `0` test cases.

## 8. Known Limitations
1. Synthetic dataset (`seed=42`) — not live production fraud data.
2. Sparse post-period `reviewed_outcomes` (40 rows) — no predictive accuracy/recall claims.
3. In-sample Isolation Forest descriptive ranking (not out-of-sample validation).
4. Elapsed calendar-hour UTC SLA targets (no regional holiday calendar).
5. No real-time streaming, payment integrations, automatic account blocking, or binary uploads.
6. Automated PNG browser screenshots blocked in this environment (`RR-29`: `PARTIAL`; see `evidence/screenshots/README.md`).
7. Clean-machine PyPI install in a blank OS VM was not run in this sandbox; clean-directory/fresh-DB reproduction was verified using the existing Python 3.11 `.venv`.
