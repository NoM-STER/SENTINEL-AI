# SENTINEL AI ML — Phase 10: Model Comparison & Dataset Readiness Report

**Version:** 1.0.0  
**Date:** October 18, 2026  
**Status:** Completed & Validated  
**Module:** `sentinel-ml`  
**Datasets:** 
- IEEE-CIS Fraud Detection Benchmark (Supervised Research Baseline, 590,540 transactions)
- Sentinel-Native Telemetry (Phase 9 SQLite Schema V1, 2,325 transactions)

---

## 1. Executive Summary

Phase 10 conducts a rigorous, reproducible, and scientifically honest comparison between supervised fraud detection models and unsupervised anomaly detection baselines. Concurrently, it performs a strict data-quality and provenance audit of the Phase 9 verified label ingestion pipeline outputs.

### Key Findings
1. **Native Dataset Admission Decision**: **INSUFFICIENT VERIFIED LABELS**.
   - Out of 2,325 SQLite transactions, only **41 records** carry conclusive labels (20 `CONFIRMED_FRAUD`, 21 `CONFIRMED_LEGITIMATE`).
   - All 41 seeded labels originate from internal analyst UI button clicks on heuristic alerts (`LEGACY_APP_TELEMETRY`), with zero external dispute/chargeback feed confirmations (`evidence_event_id IS NULL`).
   - **98.2% of transactions (2,284 / 2,325)** remain in the `UNMATURED` observation state.
   - In strict compliance with the Phase 10 protocol and dataset admission safeguards, **no native supervised model was trained or promoted**.
2. **Supervised IEEE-CIS Benchmark**:
   - Compared **XGBoost (historical baseline)**, **Regularized Logistic Regression ($L_2$, balanced)**, and **LightGBM (Histogram GBDT)** across an identical 70/15/15 chronological split (413,378 train, 88,581 validation, 88,581 held-out test).
   - **LightGBM achieved parity with XGBoost** while training in **17.85 seconds** (CPU) versus 410.0 seconds (GPU):
     - Test PR-AUC: LightGBM **0.55024** vs. XGBoost **0.54809** vs. Logistic Regression **0.17221**.
     - Test ROC-AUC: LightGBM **0.90524** vs. XGBoost **0.90183** vs. Logistic Regression **0.82767**.
     - Test Brier Score (Calibration): LightGBM **0.02184** vs. XGBoost **0.02188** vs. Logistic Regression **0.14986**.
   - Tree-based histogram methods demonstrated overwhelming superiority over linear models on tabular fraud data characterized by extreme class imbalance (3.48% fraud) and complex non-linear feature interactions.
3. **Native Anomaly Detection Baseline**:
   - Compared **Robust Statistical Distance (MAD)** against **Isolation Forest** on the 9-feature native schema.
   - At a 1.0% operational alert budget, the Robust Statistical Detector flagged 2.04% of transactions with an ultra-lightweight inference latency of **0.0076 ms (131,000 QPS)**, whereas Isolation Forest required **7.76 ms (128 QPS)**.
   - In strict adherence to scientific integrity, anomaly scores denote multi-attribute empirical distance from normal behavior, **not fraud probabilities**. Supervised classification metrics remain marked uncomputable on native traffic until external chargeback feeds mature.

---

## 2. Validation of Phase 9 Dataset Outputs

An exhaustive audit of the Phase 9 ingestion outputs and SQLite database (`sentinel_fraud.db`) was conducted using disposable inspection tools.

### A. Label Maturity and Provenance Audit
| Label State | Record Count | Target Numeric Label | Provenance Source | External Evidence Event | Maturity Status |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `CONFIRMED_FRAUD` | 20 | `1` | `LEGACY_APP_TELEMETRY` | `NULL` (0/20) | Matured (Legacy) |
| `CONFIRMED_LEGITIMATE` | 21 | `0` | `LEGACY_APP_TELEMETRY` | `NULL` (0/21) | Matured (Legacy) |
| `UNMATURED` | 2,284 | `NULL` | `LEGACY_APP_TELEMETRY` | `NULL` | In Maturation Window |
| **Total** | **2,325** | — | — | — | — |

External ingestion table counts:
- `batch_ingestion_records`: **0**
- `dispute_events`: **0**
- `label_lifecycle_history`: **0**
- `audit_sampling_records`: **0**

### B. Data Leakage and Pipeline Sanity Checks
- **Target in Features**: Verified `False`. Target label is strictly excluded from feature extraction.
- **PII and Post-Outcome Stripping**: Verified `PASS`. None of `risk_score`, `verdict`, `dominant_threat`, `analyst_status`, `ip_address`, `user_name`, or `card_masked` appear in the export schema.
- **Chronological Split Inversions**: Verified `PASS`. Temporal boundaries strictly satisfy $\max(T_{\text{train}}) \le \min(T_{\text{val}}) \le \max(T_{\text{val}}) \le \min(T_{\text{test}})$.
- **Entity Overlap**: Verified `PASS`. Zero transaction ID overlap between train and test partitions.
- **Point-in-Time Causality**: Verified `PASS`. `NativeFeatureExtractor` queries exclusively past transactions (`tx_timestamp < current_timestamp`).

### C. Sample Size and Selection Bias Reality
Simulating a 70/15/15 chronological export on the 41 eligible records yields:
- **Train Partition**: 28 samples (14 fraud, 14 legit)
- **Validation Partition**: 6 samples (3 fraud, 3 legit)
- **Held-Out Test Partition**: 7 samples (3 fraud, 4 legit)

> [!CAUTION]
> **Severe Selection Bias & Small-Sample Hazard**:
> 1. Evaluating or training a supervised model on 28 training samples is statistically meaningless and prone to catastrophic over-fitting.
> 2. All 20 fraud cases in `sentinel_fraud.db` were flagged by the Java heuristic engine and subsequently approved by an analyst. Unflagged transactions were never audited. Training a model on this selection-biased cohort would merely teach the model to mimic the heuristic thresholds rather than detect genuine fraud patterns.

---

## 3. Native Dataset Readiness Decision

```mermaid
flowchart TD
    A["Phase 9 Ingestion Pipeline Outputs"] --> B{"External Disputes Ingested?"}
    B -- "No (0 dispute events)" --> F["Blocker 1: Zero External Feeds"]
    A --> C{"Conclusive Fraud Samples >= 100?"}
    C -- "No (Only 20 frauds)" --> G["Blocker 2: Inadequate Sample Size"]
    A --> D{"Approved Traffic Audited?"}
    D -- "No (2,284 Unmatured)" --> H["Blocker 3: Selection Bias"]
    
    F --> DECISION["VERDICT: INSUFFICIENT VERIFIED LABELS"]
    G --> DECISION
    H --> DECISION
    
    DECISION --> ACTION["Strict Protocol Guard:<br/>DO NOT TRAIN NATIVE SUPERVISED MODEL"]
```

### Official Decision
**INSUFFICIENT VERIFIED LABELS** (and **Requires Additional Data Collection**)

### Documented Blockers
1. **Zero External Verification Feeds**: No card network chargeback records (Visa TC40, Mastercard SAFE) have been ingested into `dispute_events`. All current labels derive from legacy app analyst UI button clicks.
2. **Extreme Sample Scarcity**: Exactly 20 fraud transactions exist in the entire database. Statistical convergence in supervised learning requires $\ge 100\text{ to }500$ independent, confirmed positive cases.
3. **Severe Heuristic Selection Bias**: 100% of positive fraud cases were filtered through the rule engine's high-risk alerts. Approved transactions without alerts have never undergone audit review.
4. **98.2% Unmatured Telemetry**: 2,284 of 2,325 transactions remain in the `UNMATURED` state pending observation window completion (45–90 days).

---

## 4. Supervised IEEE-CIS Benchmark Comparison

The IEEE-CIS Fraud Detection dataset was evaluated across three distinct model families using an identical 70/15/15 chronological split (Train: 413,378; Val: 88,581; Test: 88,581; 433 tabular features).

### A. Comprehensive Model Comparison Matrix (Held-Out Test Set)

| Metric / Dimension | Model 1: XGBoost (Baseline) | Model 2: Logistic Regression ($L_2$) | Model 3: LightGBM (Histogram) |
| :--- | :---: | :---: | :---: |
| **Model Family** | Extreme Gradient Boosted Trees | Regularized Linear Classifier | Histogram Gradient Boosted Trees |
| **Implementation / Framework** | `xgboost` 3.4.1 | `scikit-learn` 1.9.1 | `lightgbm` 4.7.0 |
| **Compute Device** | NVIDIA CUDA GPU (RTX 5070) | CPU (x86_64) | CPU (Multi-threaded) |
| **Training Duration** | 410.00 s | 62.59 s | **17.85 s** |
| **Model Complexity / Size** | 1,000 trees / 5.33 MB | 433 weights / **21.6 KB** | 476 trees / 3.35 MB |
| **Validation Operating Threshold** | 0.17955 | 0.90465 | 0.18578 |
| **Test ROC-AUC** | 0.90183 | 0.82767 | **0.90524** |
| **Test PR-AUC (Average Precision)** | 0.54809 | 0.17221 | **0.55024** |
| **Test Precision (at 1% Val FPR)** | 0.55258 | 0.28667 | **0.55667** |
| **Test Recall (at 1% Val FPR)** | **0.49595** | 0.33214 | 0.48751 |
| **Test Achieved FPR** | 0.01448 | 0.02980 | **0.01400** |
| **Test F1-Score** | **0.52274** | 0.30774 | 0.51980 |
| **Brier Score (Calibration)** | 0.02188 | 0.14986 | **0.02184** |
| **Alert Budget @ 1% (Top 886 alerts)** | Precision: **0.89052** \| Recall: **0.25592** | Precision: 0.06205 \| Recall: 0.02498 | Precision: 0.88488 \| Recall: 0.25430 |
| **Alert Budget @ 2% (Top 1,772 alerts)** | Precision: 0.71727 \| Recall: 0.41226 | Precision: 0.24097 \| Recall: 0.13850 | Precision: **0.72009** \| Recall: **0.41388** |
| **Alert Budget @ 5% (Top 4,430 alerts)** | Precision: **0.41445** \| Recall: **0.59552** | Precision: 0.26569 \| Recall: 0.38177 | Precision: 0.40926 \| Recall: 0.58806 |
| **Mean Single-Sample Latency** | 0.3356 ms | **0.1665 ms** | 0.9026 ms |
| **p95 Single-Sample Latency** | 0.4115 ms | **0.2859 ms** | 1.0297 ms |
| **Estimated Single-Thread Throughput** | ~2,980 QPS | **~6,006 QPS** | ~1,108 QPS |

### B. In-Depth Comparative Analysis

#### 1. LightGBM vs. XGBoost
- **Performance Equivalence**: LightGBM achieved a test PR-AUC of **0.55024** and ROC-AUC of **0.90524**, edging slightly ahead of XGBoost (**0.54809** and **0.90183**).
- **Training Efficiency**: LightGBM completed training in **17.85 seconds** (CPU) versus 410.0 seconds for XGBoost on the RTX 5070 GPU. Early stopping triggered at iteration 476.
- **Operational Precision**: At the critical 1% operational alert budget, XGBoost achieved **89.05% precision** (789 frauds caught in 886 alerts) while LightGBM achieved **88.49% precision** (784 frauds caught in 886 alerts).

#### 2. The Linear Classifier Deficit (Logistic Regression)
- **Extreme Precision Collapse**: Regularized Logistic Regression collapsed to a PR-AUC of **0.17221** and Test Precision of **28.67%** at the operating threshold.
- **Underlying Cause**: Financial fraud patterns are inherently non-linear and conditional (e.g., amount anomalies conditioned on card brand, country mismatch conditioned on device trust, velocity conditioned on card age). Linear hyperplanes cannot capture multi-way tabular interactions without exhaustive manual feature cross-engineering.
- **Tail Miscalibration**: Logistic Regression yielded a poor Brier score of **0.14986** due to probability saturation on unscaled outliers.

---

## 5. Anomaly Detection Method Comparison (Native Feature Space)

Evaluating the two native anomaly baselines on the 9-feature native schema (`NATIVE_FEATURE_NAMES`):

| Evaluation Dimension | Robust Statistical Distance (MAD) | Isolation Forest |
| :--- | :---: | :---: |
| **Methodology** | Continuous MAD Z-scores + Additive Discrete Penalties | Non-parametric Recursive Random Partitioning |
| **Training Duration** | **0.30 ms** | 68.20 ms |
| **Model Artifact Size** | **950 bytes (JSON)** | 2.88 MB (Joblib) |
| **Validation Operating Threshold (1% Target)** | 7.5248 | 0.5861 |
| **Test Flagged Anomaly Rate** | 2.04% (7 / 343 transactions) | 2.62% (9 / 343 transactions) |
| **Score Distribution (Median / Mean / Max)** | 4.37 / 27.37 / 2,260.30 | 0.446 / 0.457 / 0.654 |
| **Mean Single-Transaction Latency** | **0.0076 ms** (7.6 $\mu\text{s}$) | 7.76 ms |
| **Single-Thread Throughput** | **~131,000 QPS** | ~128 QPS |
| **Interpretability** | Exact per-feature deviation breakdown | Feature path heuristic |
| **Ground-Truth Classification Metrics** | **Marked Uncomputable** | **Marked Uncomputable** |

### Scientific Integrity Note
Neither detector computes fraud probabilities. Rather, they quantify multi-attribute deviation from normal historical banking telemetry. In the absence of independently verified ground-truth labels, alert counts must never be cited as fraud detection accuracy.

---

## 6. Generated Artifacts & Machine-Readable Manifests

All new Phase 10 artifacts have been persisted with unique naming, preserving all existing historical artifacts:

| Artifact Path | Format | Description |
| :--- | :---: | :--- |
| [`configs/experiment_comparison.yaml`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/configs/experiment_comparison.yaml) | YAML | Master configuration for Phase 10 model comparisons |
| [`artifacts/model_comparison_results.json`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/artifacts/model_comparison_results.json) | JSON | Machine-readable metrics, alert budgets, latency, and calibration |
| [`artifacts/native_dataset_readiness_audit.json`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/artifacts/native_dataset_readiness_audit.json) | JSON | Evidence-based native dataset readiness audit and blocker report |
| [`artifacts/sentinel_logistic_regression.joblib`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/artifacts/sentinel_logistic_regression.joblib) | Joblib | Fitted Logistic Regression model, imputer, and scaler bundle |
| [`artifacts/sentinel_lightgbm.joblib`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/artifacts/sentinel_lightgbm.joblib) | Joblib | Fitted LightGBM booster with metadata and operational threshold |
| [`src/models/train_supervised_benchmarks.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/models/train_supervised_benchmarks.py) | Python | Reproducible multi-model training and evaluation script |
| [`tests/test_model_comparison_and_readiness.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/tests/test_model_comparison_and_readiness.py) | Python | Verification test suite (6 tests covering splits, leakage, budgets) |

---

## 7. Recommended Next Steps for Phase 11

Before attempting supervised model development or Java integration:
1. **Dispute Feed Ingestion**: Ingest realistic multi-month CSV chargeback batches (Visa TC40 / Mastercard SAFE) using `CSVIngestionEngine` to accumulate verified fraud labels with authentic ARN and Network TX ID provenance.
2. **Maturation Window Elapse**: Allow clean transactions to progress through the 90-day observation window to accumulate verified legitimate transactions ($y=0$).
3. **Approved Traffic Sampling**: Execute the stratified random audit sampler on approved traffic to establish unbiased baseline fraud rates.
4. **Sample Threshold Gate**: Do not train a native supervised model until at least **250 independently verified chargeback cases** and **2,500 matured legitimate cases** are recorded in `transaction_labels`.
5. **Java Heuristic Coexistence**: Maintain the Java Swing application's deterministic rule-based engine as the primary defense while collecting verified labels asynchronously in the background.

---

## 8. Final Constraint & Boundary Checklist
- [x] Java source code, SQLite transactions, and rule engine untouched.
- [x] Zero research models connected to the live Java application.
- [x] Zero models promoted or described as production-ready.
- [x] Heuristic verdicts and unverified analyst states strictly excluded from ground truth.
- [x] No fabricated labels or assumptions of legitimacy for unadjudicated transactions.
- [x] All 68 tests across the repository passing cleanly.
- [x] Execution halted at Phase 10 awaiting user review.
