# RiskRadar — Comparative Model Intelligence Methodology

Compares two genuinely distinct analytical paradigms over the **exact same eligible customer population and `as_of` cutoff**:

1. **Deterministic Rule Engine (`R01`–`R06`)**: Configured, explainable business risk signals.
2. **Isolation Forest (`isolation-forest-v1.0`)**: Unsupervised statistical unusualness relative to the training cohort.

## Comparison Metrics

- **Top-K overlap (default K=20)**:
  - `intersection_count = |TopK_rules ∩ TopK_anomaly|`
  - `union_count = |TopK_rules ∪ TopK_anomaly|`
  - `overlap_percentage = (intersection_count / union_count) * 100`
- **Spearman rank correlation**: Non-parametric rank correlation computed across eligible customers; safely returns `null` when undefined.
- **Deterministic tie-breaking**: Rules ordered by `(band_order, -score, customer_id)`; anomalies by `(-anomaly_score, customer_id)`.

## Disagreement Groups

- **`agreement`**: Rule score >= 30 AND (anomaly flag OR anomaly score >= 55).
- **`rule_only`**: Rule-high, anomaly-normal — inspect triggering rule evidence.
- **`anomaly_only`**: Rule-low, anomaly-high — inspect descriptive feature z-score deviations.
- **`neither`**: Not prioritized by either approach at the cutoff.

Neither method automatically overrides the other or alters Prompt 05 risk scores.
