# RiskRadar — Temporal Correctness & Leakage Prevention

## Strict Inequality Rule

For every point-in-time feature snapshot at UTC cutoff `as_of`:

```text
as_of - lookback_window  <=  event_timestamp  <  as_of
```

- **Lower boundary**: inclusive (`>=`).
- **Upper boundary**: strictly exclusive (`<`).
- Events occurring **exactly at** `as_of` are excluded.
- Events occurring **after** `as_of` are excluded.
- Peer devices used to detect device sharing must also satisfy `first_seen_at < as_of`.
- `reviewed_outcomes` (November 2026) are **never** queried by `feature_service.py` or `risk_engine.py`.

## Timezone Normalization

All timestamps (ISO-8601 `Z`, offset strings like `+07:00`, `DD/MM/YYYY HH:MM:SS`, `YYYY-MM-DD HH:MM:SS`, date-only) are normalized to canonical UTC `YYYY-MM-DDTHH:MM:SSZ` prior to comparison. Thus `2026-10-15T19:00:00+07:00` and `2026-10-15T12:00:00Z` evaluate identically.

## Challenge Verification

See `tests/challenge/test_temporal_leakage.py` and `evidence/temporal-leakage-check.json`:
1. Computes historical features for a customer at `2026-10-15T12:00:00Z`.
2. Inserts future failed logins, rapid high-value top-ups, a future shared peer device, and a November `confirmed_fraud` reviewed outcome.
3. Recomputes features for `2026-10-15T12:00:00Z` (including `force_recompute=True`).
4. Confirms the historical feature vector is **bit-for-bit identical** before and after inserting future records.

## Scoring Layer Temporal Guarantees (Prompt 05)

- `score_customer` strictly evaluates the point-in-time `FeatureSnapshot` for `(customer_id, as_of)` — it **never** queries future transactions, future logins, or `reviewed_outcomes`.
- Supplying an explicit `feature_snapshot_id` belonging to another customer or a different `as_of` timestamp raises HTTP `422` (`incompatible_feature_snapshot`).
- Forced recomputation preserves prior historical snapshots by writing a revision tag (`risk-rules-v1.0+rev2`), preventing silent overwriting of past risk assessments.
- Queue and overview endpoints deduplicate revisions to the latest snapshot per customer at the requested `as_of`.
- See `evidence/risk-temporal-check.json` and `tests/unit/test_risk_scoring_prompt05.py::test_db_backed_historical_score_unaffected_by_future_events`.

## Isolation Forest Temporal Guarantees (Prompt 06)

- `train_anomaly_model` filters `FeatureSnapshot` strictly to `as_of == training_cutoff` and `feature_version == f_ver`, excluding future snapshots and post-period `reviewed_outcomes`.
- `StandardScaler` preprocessing is fit strictly on the training population at `training_cutoff` and persisted with the model artifact.
- `compare_persisted_models` aligns both rule snapshots and anomaly results on the **exact same `as_of` cutoff and customer population**.
- See `evidence/anomaly-temporal-check.json` and `tests/unit/test_anomaly_prompt06.py`.
