# Risk Scoring & Anomaly Detection Methodology

## 1. Deterministic Explainable Rule Engine (`R01`–`R06`)

Formula:

$$R(c, t) = \min\left(100, \sum_{i=1}^{6} w_i(c, t)\right)$$

All weights, labels, thresholds, windows, and neutral analyst explanations live centrally in [`app/services/reason_registry.py`](../app/services/reason_registry.py) and are served live via `GET /api/v1/risk/registry` and `GET /api/v1/analytics/methodology`.

### Priority Bands & Assessment Status

| Score | Band | Operational Interpretation |
| --- | --- | --- |
| `0–29` | Low | Low investigation priority (not a guarantee of safety) |
| `30–59` | Medium | Requires monitoring or targeted review |
| `60–79` | High | Prioritize investigation |
| `80–100` | Critical | Highest investigation priority |

Assessment coverage (`assessment_status`: `assessed`, `limited`, `unassessed`) is tracked **separately** from risk band. Unassessed (`no_activity` or unsnapped) customers are excluded from the default risk queue and never counted as Low risk in executive analytics.

### Active Rules (`risk-rules-v1.0` / `risk-rules-v1.0-p05`)

| Rule ID | Reason Code | Trigger Condition | Points | Window |
| --- | --- | --- | ---: | --- |
| `R01` | `FAILED_LOGIN_SPIKE` | `failed_logins_24h >= 5` | +20 | `[as_of - 24h, as_of)` |
| `R02` | `RAPID_TOPUPS` | `topups_1h >= 3` | +15 | `[as_of - 1h, as_of)` |
| `R03` | `SUSPICIOUS_DEVICE_SEQUENCE` | `new_device_failed_login_high_value_seq == True` | +25 | `[as_of - 7d, as_of)` |
| `R04` | `HIGH_TOPUP_AMOUNT` | `topup_amount_24h >= 1,000,000 IDR` | +15 | `[as_of - 24h, as_of)` |
| `R05` | `RAPID_TRANSACTIONS` | `rapid_transactions_10m >= 3` | +15 | Rolling 10m in `[as_of - 24h, as_of)` |
| `R06` | `SHARED_DEVICE_WITH_SIGNALS` | `shared_device_accounts >= 1` AND `>= 1` rule in `R01`–`R05` triggered | +10 | `< as_of` |

### Mandatory Safeguards

1. **Shared device alone = 0 pts**: Legitimate household sharing never triggers `R06` alone.
2. **`legacy_blocked` alone = 0 pts**: Unverified historical flag never enters scoring.
3. **No missing-data penalty**: Missing/unavailable features never add points.
4. **No duplicate-event inflation**: Unique constraints at ingestion and distinct counts in features prevent double counting.
5. **Reproducibility**: Same `FeatureSnapshot` + `method_version` always yields the exact same integer score and reason codes.

## 2. Alternative Ranking: Isolation Forest (`isolation-forest-v1.0`)

- **Algorithm**: `sklearn.ensemble.IsolationForest(n_estimators=200, contamination=0.05, random_state=42)`
- **Preprocessing**: `StandardScaler` (`standard-scaler-v1.0`) fit **strictly** on the training cohort and persisted inside `data/models/isolation-forest-v1.0.joblib` (SHA-256 verified before load).
- **Feature set (`if-features-v1.0`, 10 numeric features)**: `failed_logins_24h`, `failed_logins_7d`, `new_devices_7d`, `unique_devices_30d`, `shared_device_accounts`, `topups_1h`, `topup_amount_24h`, `high_value_transactions_24h`, `rapid_transactions_10m`, `event_count_total_prior`.
- **Excluded inputs**: Customer/device IDs, risk scores/bands, rule reasons, investigation status, and `reviewed_outcomes`.
- **Score direction & flag semantics**: Raw `decision_function(X_scaled)` is inverted and min-max scaled against training reference bounds `[-0.284091, +0.101793]` onto `[0, 100]` (higher = more anomalous). `anomaly_flag = (predict(X_scaled) == -1)` yields **`15`** flagged out of `288` active customers (`iso.offset_ = -0.63447950 == np.percentile(score_samples, 5.0)`).
- **Prerequisite guard**: Rejects training when eligible samples `< ANOMALY_MIN_SAMPLES` (default `20`) or variance is zero.
- **Comparison metrics (`2026-10-31T23:59:59Z`, `N = 288`)**: Top-20 overlap **`15 / 25 union (60.0%)`**, Spearman **`0.6093`** (`p = 1.17e-30`), disagreement groups (`rule>=30` & `(flag OR score>=55)`): `agreement: 26`, `rule_only: 9`, `anomaly_only: 15`, `neither: 238` (pure `anomaly_flag == True`: `14 / 21 / 1 / 252`).
- **In-sample disclosure**: The persisted model was fitted and ranked on the **same 288 active customers** at `2026-10-31T23:59:59Z`. Results represent an **in-sample descriptive ranking**, **not** out-of-sample or independent fraud-detection accuracy. Anomaly scores are **never** fraud probabilities.
