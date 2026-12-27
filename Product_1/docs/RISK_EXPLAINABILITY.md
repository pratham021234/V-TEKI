# RiskRadar — Risk Explainability Standard

Every risk score returned by RiskRadar answers eight analyst questions:

1. **Why did this customer receive this score?** — `score`, `band`, `assessment_status`, and neutral disclaimer.
2. **Which rules contributed?** — `triggered_rule_ids` (`R01`–`R06`) and `reasons`.
3. **How many points did each rule contribute?** — `contributions` array + horizontal Plotly bar chart in Customer Investigation UI.
4. **What actual feature values triggered each rule?** — `observed_value` and `threshold` per reason.
5. **Which time window was evaluated?** — `observation_window` and `windows` dictionary (`1h_start`, `24h_start`, `7d_start`, `30d_start`, `as_of_exclusive`).
6. **Which feature snapshot and scoring version were used?** — `feature_snapshot_id`, `feature_version`, and `method_version`.
7. **Which signals were unavailable or insufficient?** — `assessment_status`, `observation_status`, `missing_data_flags`, and `unavailable_features`.
8. **What should an analyst verify next?** — `next_verification_step` directly from `reason_registry.py`.

## Neutral Language Policy

RiskRadar never emits accusatory labels (`"fraudster"`, `"fraud probability is 95%"`, `"fraud confirmed"` unless explicitly recorded by an authorized analyst inside `investigations`).
