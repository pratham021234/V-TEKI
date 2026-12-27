# RiskRadar — Prompt 09 Implementation & Final Submission Plan

## 1. Phase 1 Audit Findings

### Blueprint Acceptance Criteria (`RR-01`–`RR-19`) & Existing Tracker
- All core Prompt 01–08.1 capabilities are implemented, audited, and verified by **140 passing tests** (`evidence/test-results.txt`).
- **Real submission-readiness gaps identified during Prompt 09 audit:**
  1. `requirements.txt` omitted direct pin for `joblib` (imported directly by `app/services/anomaly_service.py`; works transitively via `scikit-learn`, should be pinned explicitly).
  2. `README.md` was stale from Prompt 01–04:
     - Still referenced old `IsolationForest(n_estimators=100, contamination="auto")` instead of persisted `isolation-forest-v1.0` (`n_estimators=200, contamination=0.05, random_state=42`, SHA-256 artifact, in-sample disclosure).
     - Missing Windows CMD sequence, `/api/v1/anomaly/*`, `/api/v1/cases/*`, `/api/v1/analytics/*`, and 2 new screens (`Risk Analytics`, `Case Management`).
     - Published literal demo passwords in the Markdown table — must reference `.env.example` env vars instead of hardcoded passwords.
  3. `docs/FINAL_ACCEPTANCE_CHECKLIST.md` contained stale text in `RR-02` (`6,305` vs actual `6,506` raw), `RR-04` (`15` vs actual `24` tables), and `RR-30` (`7` vs actual `9` screens).
  4. Missing `docs/REVIEWER_DEMO_GUIDE.md`, `evidence/execution-report.md`, and `evidence/final-environment-report.json`.
  5. Missing isolated clean-environment verification (fresh temp dir, fresh SQLite DB, seed-42 generation, init DB, ingestion, features, scoring, Isolation Forest training/inference, E2E case workflow, failure cases, and persistence check).

## 2. Execution Plan
1. **Verify Workflows A–G & Clean Setup** in an isolated temporary directory (never mutating `data/riskradar.db` or `data/models/`).
2. **Pin `joblib`** in `requirements.txt` and reconcile `README.md` (all 24 required sections + accurate Windows CMD commands + no literal passwords).
3. **Create `docs/REVIEWER_DEMO_GUIDE.md`** (5-minute blueprint sequence + concise technical explanation).
4. **Generate `evidence/execution-report.md` and `evidence/final-environment-report.json`** from real isolated execution outputs.
5. **Attempt genuine screenshot capture** only if a real local browser/automation binary works; otherwise keep `RR-29` honestly `PARTIAL` with exact blocker documented.
6. **Reconcile `docs/FINAL_ACCEPTANCE_CHECKLIST.md`** with full blueprint `RR-01`–`RR-19` traceability matrix + 12-item completion tracker + final submission gates.
7. **Run final checks** (complete regression suite if any Python code changes; live API + 9-page UI + DB integrity + artifact checksum check).
8. **Write `docs/PROMPT_09_FINAL_AUDIT.md`** and stop without committing or starting Prompt 10.
