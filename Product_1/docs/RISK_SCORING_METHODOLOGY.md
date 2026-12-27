# RiskRadar — Risk Scoring Methodology (`risk-rules-v1.0`)

## Purpose & Responsible-Use Positioning

RiskRadar computes a deterministic **0–100 integer investigation-prioritization signal**. It is **not** a fraud probability, confirmed fraud verdict, replacement for analyst judgment, or automatic account-blocking trigger.

## Formula

```text
score = min(100, sum(points for each triggered rule in R01–R06))
```

Each rule fires at most once per customer per scoring snapshot.

## Rules & Thresholds

| Rule ID | Code | Trigger | Points | Window |
| --- | --- | --- | ---: | --- |
| `R01` | `FAILED_LOGIN_SPIKE` | `failed_logins_24h >= 5` | +20 | `[as_of - 24h, as_of)` |
| `R02` | `RAPID_TOPUPS` | `topups_1h >= 3` | +15 | `[as_of - 1h, as_of)` |
| `R03` | `SUSPICIOUS_DEVICE_SEQUENCE` | `new_device_failed_login_high_value_seq == True` | +25 | `[as_of - 7d, as_of)` |
| `R04` | `HIGH_TOPUP_AMOUNT` | `topup_amount_24h >= 1,000,000 IDR` | +15 | `[as_of - 24h, as_of)` |
| `R05` | `RAPID_TRANSACTIONS` | `rapid_transactions_10m >= 3` | +15 | Rolling 10m in `[as_of - 24h, as_of)` |
| `R06` | `SHARED_DEVICE_WITH_SIGNALS` | `shared_device_accounts >= 1 AND >= 1 rule in R01–R05` | +10 | `< as_of` |

### R04 Threshold Rationale (`topup-24h-baseline-v1.0`)

In the synthetic digital wallet dataset, routine customer top-ups range between **25,000–290,000 IDR** per event (rarely exceeding ~500,000 IDR in 24h). Setting `HIGH_TOPUP_24H_THRESHOLD = 1,000,000 IDR` statically (never derived from future events or reviewed labels) cleanly flags elevated cumulative funding bursts while keeping normal customers at 0 points.

## Risk Bands & Assessment Status

| Score | Band |
| --- | --- |
| `0–29` | Low |
| `30–59` | Medium |
| `60–79` | High |
| `80–100` | Critical |

Assessment coverage is tracked **separately** from risk band (no 5th band):
- `assessed` — `sufficient` feature history (`>= 3` events & device present)
- `limited` — `limited_history` or `missing_device_info`
- `unassessed` — `no_activity` (0 prior events strictly `< as_of`)

## Mandatory Safeguards

- **Shared device alone = 0 points** (`R06` requires at least one qualifying rule `R01–R05`).
- **`legacy_blocked` = 0 points** (never passed into `evaluate_rules`).
- **Missing or unavailable features = 0 points** (surfaced via `unavailable_features` & `assessment_status`).
- **Snapshot immutability**: Repeated calls reuse the existing snapshot (`idempotent_reused: true`). `force_recompute=true` (Admin only) writes a new revision (`risk-rules-v1.0+rev2`) so historical snapshots are never overwritten.
