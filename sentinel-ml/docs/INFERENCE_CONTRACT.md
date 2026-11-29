# SENTINEL AI ML — Inference Contract Specification (v1.0.0)

## Overview
This document defines the strict, language-agnostic input and output schema for the SENTINEL AI Machine Learning inference component. The inference engine is designed to run in-process (e.g. via ONNX Runtime Java bindings `com.microsoft.onnxruntime`) or over an isolated microservice boundary.

---

## 1. Input Payload Contract

The inference engine expects a structured map or tensor of normalized transaction features available at decision time:

```json
{
  "schema_version": "1.0.0",
  "transaction_id": "TX-99824",
  "transaction_timestamp": 1792050734000,
  "features": {
    "transaction_amt": 185.50,
    "product_cd": "W",
    "card_bin": "491200",
    "card_network": "visa",
    "card_type": "credit",
    "addr_region": 315,
    "addr_country": 87,
    "dist_billing_shipping": 12.4,
    "email_domain_match": 1,
    "user_velocity_60s": 2,
    "user_velocity_24h": 4,
    "time_since_last_tx_sec": 4820.0,
    "amount_zscore_baseline": 1.45,
    "is_anonymized_network": 0,
    "device_trust_match": 1
  }
}
```

### Input Preconditions
- **Missing Values**: Missing values in numerical attributes MUST be represented as IEEE 754 NaN or `null`, allowing tree algorithms to apply learned optimal split directions.
- **Strict Isolation**: Prediction-time payloads MUST NOT contain future post-settlement features (e.g., chargeback signals, analyst override tags).

---

## 2. Output Response Contract

The inference engine returns an objective risk assessment without claiming fabricated probability certainty unless explicitly calibrated:

```json
{
  "schema_version": "1.0.0",
  "model_version": "sentinel-xgb-v1.0.0",
  "prediction_timestamp": 1792050734015,
  "execution_latency_ms": 1.84,
  "risk_score": 0.384,
  "calibrated_probability": 0.0412,
  "calibration_applied": "isotonic_validation_split_v1",
  "verdict_recommendation": "APPROVED",
  "decision_thresholds": {
    "review_threshold": 0.550,
    "block_threshold": 0.800
  },
  "feature_attributions": [
    {
      "feature_name": "amount_zscore_baseline",
      "impact_value": 0.125,
      "risk_direction": "increasing"
    },
    {
      "feature_name": "device_trust_match",
      "impact_value": -0.180,
      "risk_direction": "decreasing"
    }
  ]
}
```

### Definitions:
- `risk_score`: Continuous value $[0.0, 1.0]$ representing the raw model score (e.g. sigmoid of the margin).
- `calibrated_probability`: Only populated if post-training empirical calibration (Platt scaling / Isotonic regression) is performed against an independent validation split. If uncalibrated, this field is `null` and `calibration_applied` is `"none"`.
- `verdict_recommendation`: Derived deterministically by comparing `risk_score` against validation-set tuned thresholds:
  - `risk_score < review_threshold` $\rightarrow$ `APPROVED`
  - `review_threshold <= risk_score < block_threshold` $\rightarrow$ `CHALLENGE_3DS` (Step-up authentication)
  - `risk_score >= block_threshold` $\rightarrow$ `AUTO_BLOCKED`
