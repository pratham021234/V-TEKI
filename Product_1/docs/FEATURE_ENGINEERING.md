# RiskRadar — Point-in-Time Feature Engineering (`features-v1.0`)

## Architecture

- **Central Registry**: `app/services/feature_registry.py` (`GET /api/v1/features/registry`) — single source of truth for feature version, data types, formulas, source tables, lookback windows, cutoff semantics, missing-data behavior, and business interpretation.
- **Computation Engine**: `app/services/feature_service.py` — reusable pure computation function (`compute_customer_features_from_data`) plus indexed single-customer & single-pass batch persistence (zero N+1 queries!).
- **Persistence**: `feature_snapshots` table with unique constraint on `(customer_id, as_of, feature_version)`.

## Monetary Precision & Deterministic Threshold

- `topup_amount_24h` sums `Decimal(tx.amount)` for **successful** top-up transactions only, quantized to 2 decimal places (`topup_amount_24h_decimal` preserved in evidence JSON).
- `high_value_transactions_24h` uses the fixed, versioned synthetic baseline constant `HIGH_VALUE_TX_THRESHOLD = 500,000 IDR` (`hv-baseline-v1.0`). It is never derived from future transactions or future population quantiles.

## Missing Data & History Sufficiency

Every snapshot explicitly distinguishes zero activity from missing history using `observation_status` and `missing_data_flags`:
- `no_activity` — zero prior events (`no_prior_events`)
- `missing_device_info` — events exist, zero registered devices strictly `< as_of`
- `limited_history` — 1–2 total prior events
- `sufficient` — registered device(s) and `>= 3` prior events

Missing data is **never** automatically interpreted as suspicious or silently disguised as verified low risk.

## Shared-Device Methodology

- Counts distinct **other** `customer_id`s sharing a `device_fingerprint` where **both** the customer's device and peer device satisfy `first_seen_at < as_of`.
- Repeated events from the same customer/device are never double-counted.
- Downstream scoring enforces **0 points** when shared device usage occurs without independent risk signals.

## Snapshot Idempotency Policy

Repeated calculations for the same `(customer_id, as_of, feature_version)` return the **existing persisted snapshot unchanged** (`idempotent_reused: true`) rather than silently overwriting history. Re-computation occurs only when `force_recompute=true` is passed explicitly.
