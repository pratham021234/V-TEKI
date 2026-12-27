# RiskRadar — Anomaly Detection Limitations

1. **Synthetic Data Only**: This implementation is trained on synthetic assessment data (`seed=42`) and is **not** a production-validated fraud detection model.
2. **Unusual ≠ Fraud**: Legitimate customers (travel, bulk gifting, device upgrades) can appear statistically isolated and receive high anomaly scores.
3. **No Causal Explanations**: Z-score feature deviations displayed alongside anomaly results are **descriptive context**, not proof of why an Isolation Forest tree ensemble isolated a customer.
4. **Population Sensitivity**: Anomaly scores and `contamination=0.05` flags depend directly on the training population at `training_cutoff`.
5. **No Automatic Actions**: Anomaly outputs never automatically alter Prompt 05 rule scores, block accounts, or confirm fraud.
