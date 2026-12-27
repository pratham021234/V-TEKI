# Point-in-Time Feature Dictionary (`features-v1.0`)

Every feature for customer `c` at assessment cutoff `t` (`as_of`, normalized to UTC `YYYY-MM-DDTHH:MM:SSZ`) enforces:

$$event\_timestamp < t$$

- Events **exactly at** `t` are **excluded**.
- Events **after** `t` are **excluded**.
- Devices whose `first_seen_at >= t` (including peer devices used for sharing detection) are **excluded**.
- `reviewed_outcomes` are **never** queried by the feature engine.
- Duplicate event IDs are deduplicated at ingestion and defensively in feature computation.

## Feature Catalogue (12 Features)

| Feature | Type | Window | Description | Why It Matters |
| --- | --- | --- | --- | --- |
| `failed_logins_24h` | int | `[t - 24h, t)` | Count of distinct failed login events strictly before `t` in preceding 24h | Repeated access attempts / credential stuffing |
| `failed_logins_7d` | int | `[t - 7d, t)` | Count of distinct failed login events strictly before `t` in preceding 7d | Sustained authentication friction |
| `new_devices_7d` | int | `[t - 7d, t)` | Customer devices whose `first_seen_at` falls in `[t - 7d, t)` | Device novelty / fresh takeover setup |
| `unique_devices_30d` | int | `[t - 30d, t)` | Distinct devices observed in login or transaction events in `[t - 30d, t)` | Device churn over 30 days |
| `shared_device_accounts` | int | `< t` | Distinct OTHER customer accounts sharing a `device_fingerprint` observed strictly `< t` | Context signal only — contributes **0 points alone** |
| `topups_1h` | int | `[t - 1h, t)` | Count of distinct `top_up` transactions in preceding hour | Rapid wallet funding burst |
| `topup_amount_24h` | float | `[t - 24h, t)` | Total amount (IDR) of `top_up` transactions in preceding 24h | Unusually large funding volume |
| `high_value_transactions_24h` | int | `[t - 24h, t)` | Transactions with `amount >= HIGH_VALUE_TX_THRESHOLD` (500,000 IDR) in preceding 24h | Elevated short-term financial exposure |
| `rapid_transactions_10m` | int | Rolling 10m in `[t - 24h, t)` | Maximum distinct transactions within any 10-minute rolling window over preceding 24h | Rapid automated or frantic burst activity |
| `failed_login_to_purchase` | bool | `[t - 7d, t)` | `True` if a failed login preceded a `wallet_purchase`, `transfer`, or `withdrawal` within 2h | Suspicious access-to-spend sequence |
| `new_device_failed_login_high_value_seq` | bool | `[t - 7d, t)` | `True` if a new device (7d) was followed by failed login(s) and a high-value spend transaction | Classic account-takeover escalation pattern |
| `event_count_total_prior` | int | `< t` | Total valid login + transaction events strictly `< t` | Distinguishes missing/empty history from active low-risk customers |

## Observation-History Classification

The feature engine never silently equates missing data with verified low risk. Every snapshot carries `observation_status` and `missing_data_flags`:

| Status | Condition |
| --- | --- |
| `no_activity` | Zero valid login/transaction events strictly before `as_of` |
| `missing_device_info` | Customer has events, but zero registered devices strictly before `as_of` |
| `limited_history` | 1–2 total prior events strictly before `as_of` |
| `sufficient` | Registered device(s) and `>= 3` total prior events strictly before `as_of` |
