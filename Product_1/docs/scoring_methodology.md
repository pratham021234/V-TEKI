# Risk Scoring & Anomaly Detection Methodology

## 1. Deterministic Explainable Rule Engine (`risk-rules-v1.0`)

Formula:

$$R(c, t) = \min\left(100, \sum_{i=1}^{n} w_i(c, t)\right)$$

All weights, labels, descriptions, and severity metadata live centrally in [`app/services/reason_registry.py`](../app/services/reason_registry.py) and are served dynamically via `GET /api/v1/risk/methodology`.

### Priority Bands

| Score | Category | Operational Interpretation |
| --- | --- | --- |
| `0–29` | Low | Low investigation priority (not a guarantee of safety) |
| `30–59` | Medium | Requires monitoring or targeted review |
| `60–79` | High | Prioritize investigation |
| `80–100` | Critical | Highest investigation priority |

> Risk scores are operational prioritization indices, **not** calibrated fraud probabilities.

### Scoring Rules

| Reason Code | Condition | Points | Severity |
| --- | --- | --- | --- |
| `FAILED_LOGIN_SPIKE` | `failed_logins_24h >= 5` | +20 | high |
| `RAPID_TOPUPS` | `topups_1h >= 3` | +15 | medium |
| `SUSPICIOUS_DEVICE_SEQUENCE` | `new_device_failed_login_high_value_seq == True` | +25 | critical |
| `HIGH_TOPUP_AMOUNT` | `topup_amount_24h >= 1,000,000 IDR` | +15 | medium |
| `RAPID_TRANSACTIONS` | `rapid_transactions_10m >= 3` OR `high_value_transactions_24h >= 2` | +15 | high |
| `SHARED_DEVICE_WITH_SIGNALS` | `shared_device_accounts >= 1` AND `>= 1` other rule triggered | +10 | medium |

### Mandatory Safeguards

1. **Shared device alone = 0 points**: Legitimate family members sharing a device never trigger a risk score without independent suspicious signals.
2. **`legacy_blocked` alone = 0 points**: Unverified historical operational blocks are never accepted as scoring inputs or ground truth.
3. **No duplicate-event inflation**: Events are deduplicated by unique ID both at ingestion and inside feature calculation.
4. **Missing data ≠ low risk**: Empty or missing-device histories carry explicit `observation_status` metadata (`no_activity`, `missing_device_info`, `limited_history`).
5. **Reproducibility**: Same data + same `as_of` + same `method_version` always yields the exact same score and reason codes.

## 2. Alternative Ranking: Isolation Forest (`isolation-forest-v1.0`)

- **Algorithm**: `sklearn.ensemble.IsolationForest(n_estimators=100, contamination="auto", random_state=42)`
- **Scaling**: `StandardScaler` fit strictly on active point-in-time feature vectors at `as_of`.
- **Features used (10 numeric features)**: `failed_logins_24h`, `failed_logins_7d`, `new_devices_7d`, `unique_devices_30d`, `shared_device_accounts`, `topups_1h`, `topup_amount_24h`, `high_value_transactions_24h`, `rapid_transactions_10m`, `failed_login_to_purchase`.
- **Unknown / `no_activity` policy**: Customers with zero prior events `< as_of` are excluded from model fitting and marked `no_activity`.
- **Prerequisite guard**: If fewer than `ANOMALY_MIN_SAMPLES` (default 20) active customers exist or all vectors have zero variance, the service returns an explicit `status: "unavailable"` payload with reason and sample counts rather than fabricating scores.
- **Score normalization**: Inverted `decision_function` scores are min-max scaled to `0–100` for side-by-side ranking display. Higher = more unusual relative to peers at `as_of`.
- **Comparison metrics**: Top-K overlap (count, %, Jaccard), Spearman rank correlation, agreement/disagreement matrix (`both_flagged`, `rules_only`, `anomaly_only`, `neither`), and per-customer standardized feature drivers (`z_score`).
