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
