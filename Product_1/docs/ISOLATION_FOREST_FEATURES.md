# RiskRadar — Isolation Forest Feature Set (`if-features-v1.0`)

Ordered numeric feature vector extracted strictly from `FeatureSnapshot` (`features-v1.0`):

1. `failed_logins_24h`
2. `failed_logins_7d`
3. `new_devices_7d`
4. `unique_devices_30d`
5. `shared_device_accounts`
6. `topups_1h`
7. `topup_amount_24h`
8. `high_value_transactions_24h`
9. `rapid_transactions_10m`
10. `event_count_total_prior`

## Explicitly Excluded Inputs

- `customer_id`, `device_id`, names, emails, phones, IPs
- `risk_score`, `risk_band`, rule reason codes
- `investigation_status`, analyst outcomes
- `reviewed_outcomes` (post-period labels)

## Missing & Invalid Value Policy

- Snapshots with `observation_status == "no_activity"` are excluded cleanly from training and inference.
- Missing feature keys, `None`, strings, or non-finite values raise `ValidationFailedError` rather than being silently converted to `0`.
- `StandardScaler` is fit **only** on the training population and reused unchanged at inference.
