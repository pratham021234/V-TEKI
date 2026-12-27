# RiskRadar — Methodology & Responsible-Use Policy

## Core Analytical Paradigms

1. **Deterministic Rule Engine (`R01`–`R06`, `risk-rules-v1.0`):** Additive 0–100 integer investigation prioritization score sourced from the central registry (`app/services/reason_registry.py`).
2. **Point-in-Time Features (`features-v1.0`):** 12 behavioural features obeying strict `< as_of` UTC cutoff semantics (`lower_boundary <= ts < as_of`).
3. **Isolation Forest (`isolation-forest-v1.0`):** Unsupervised statistical unusualness model (`n_estimators=200`, `contamination=0.05`, `random_state=42`, `StandardScaler`). **In-sample disclosure:** the persisted model was fitted and ranked on the same 288 active customers at `2026-10-31T23:59:59Z`; metrics represent descriptive ranking, **not** out-of-sample validation.

## Explicit Non-Goals & Safeguards

- RiskRadar **prioritizes investigations**; it does **not** declare a customer fraudulent.
- RiskRadar does **not** automatically block, freeze, or restrict customer accounts.
- Risk scores and anomaly scores are **never** fraud probabilities.
- Shared-device usage alone contributes **0 risk points**.
- `legacy_blocked` status contributes **0 risk points** (unverified historical flag).
- Post-period `reviewed_outcomes` (40 synthetic November 2026 labels) are **never** used to compute earlier historical features, scores, or Isolation Forest models, and are too sparse to claim representative fraud-detection accuracy.
- Missing observations (`no_activity` / unsnapped) are surfaced explicitly as `unassessed` rather than silently classified as Low risk.
