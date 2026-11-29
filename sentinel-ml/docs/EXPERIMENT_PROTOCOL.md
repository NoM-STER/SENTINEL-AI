# SENTINEL AI ML — Controlled Experimentation Protocol: Supervised vs. Anomaly Baselines

**Document Version:** 1.0.0  
**Governing Standard:** Controlled ML Experimentation Standard  
**Scope:** Specification for comparative evaluation of Supervised (XGBoost) vs. Unsupervised Anomaly Detection (Statistical Distance vs. Isolation Forest) on Sentinel-Native features.

---

## 1. Experiment Objective & Scientific Hypothesis

### Objective:
To design a fair, leak-free experimental framework comparing supervised gradient boosting with unsupervised anomaly detection over the **Sentinel-Native 9-feature contract**.

### Hypothesis:
In the absence of large volumes of mature ground-truth fraud labels, **unsupervised anomaly detection** can serve as an objective outlier signal to augment existing heuristic rules. However, because unsupervised methods identify *statistical rarity* rather than *malice*, their operational precision is lower than supervised models trained on verified labels. This protocol establishes rigorous metrics to measure this trade-off without confusing rarity with verified fraud.

---

## 2. Models Under Comparison

```text
                               +--------------------------------------------+
                               |     SENTINEL ML EXPERIMENTAL SUITE         |
                               +--------------------------------------------+
                                     /                              \
                                    /                                \
                                   v                                  v
                    [UNSUPERVISED ANOMALY SUITE]           [SUPERVISED SUITE]
                    (Operates on Unlabeled Data)       (Requires Admitted Labels)
                      /                      \                        |
                     v                        v                       v
          [Model 1: Statistical]    [Model 2: Isolation]    [Model 3: Native XGBoost]
          Robust Mahalanobis / MAD         Forest           Gradient Boosted Trees
```

### Model 1: Robust Statistical Distance Baseline (Unsupervised)
- **Mathematical Principle:** Measures multi-attribute deviation from historical normal spending distributions using Median Absolute Deviation (MAD) and robust covariance.
- **Formulation:**
  $$D_{\text{stat}}(x) = \sum_{j \in \text{continuous}} \left| \frac{x_j - \text{median}(X_j)}{\text{MAD}(X_j)} \right| + w_{\text{cat}} \cdot \mathbb{I}_{\text{anomaly}}$$
- **Features Used:** `amount`, `amount_zscore`, `tx_velocity_60s`, `is_vpn_tor`, `impossible_travel_flag`.
- **Scaling / Preprocessing:** RobustScaler (Median centering, IQR normalization).
- **Pros:** Completely transparent, zero black-box risk, sub-millisecond execution (<0.05 ms).
- **Cons:** Linear/additive feature assumptions; misses nonlinear interactions.

### Model 2: Isolation Forest Baseline (Unsupervised)
- **Mathematical Principle:** Recursive randomized axis-aligned space partitioning (`sklearn.ensemble.IsolationForest`). Anomalies require fewer random splits to isolate in feature space.
- **Anomaly Score Formulation:**
  $$s(x, n) = 2^{-\frac{\mathbb{E}(h(x))}{c(n)}}$$
  where $h(x)$ is path length and $c(n)$ is average path length of unsuccessful searches in a Binary Search Tree.
- **Features Used:** All 9 Sentinel-Native features.
- **Preprocessing:** Categorical variables mapped to discrete integers per schema; no monotonic scaling needed (tree invariant).
- **Hyperparameter Specification:**
  - `n_estimators`: `200`
  - `max_samples`: `256` (or `"auto"`)
  - `contamination`: `0.01` (Assumed 1.0% operational fraud contamination baseline)
  - `random_state`: `42`
- **Limitations:** Treats legitimate high-wealth or novel device transactions as anomalies unless tempered by trusted baselines.

### Model 3: Sentinel-Native XGBoost Baseline (Supervised Reference)
- **Specification:** Gradient boosted decision trees trained on native features when an admitted dataset passes `DATASET_ADMISSION_CHECKLIST.md`.
- **Hyperparameters:** `max_depth=4`, `learning_rate=0.05`, `n_estimators=500`, `early_stopping_rounds=30`.

---

## 3. Data Splitting & Contamination Protocol

```text
[Chronological Stream: Transactions T0 -> Tn]
|<------------------ Fit Fold (70%) ------------------>|<-- Val Fold (15%) -->|<-- Test Fold (15%) -->|
  Unsupervised: Fit on normal/unfiltered traffic          Tune Quantile Cutoff   Final Verification
  Supervised: Fit on matured labels (Gate 6)              Tune FPR <= 1%         Single-pass Out-of-Time
```

### Partitioning Safeguards:
1. **Strict Chronological Ordering:** Partitions ordered by timestamp $T_{\text{tx}}$ without lookahead overlap.
2. **Unsupervised Fitting:** Isolation Forest and Statistical Baselines fit **strictly on the 70% training fold**. They must never see validation or test folds during fitting.
3. **Threshold Calibration Boundary:**
   - The anomaly cutoff threshold $T_{\text{anomaly}}$ is selected **strictly on the validation fold** to achieve the target operational alert rate (e.g. top 1.0% alert budget).
   - The test fold is evaluated **exactly once** using the frozen threshold.

---

## 4. Comprehensive Metrics & Telemetry Matrix

The evaluation framework reports distinct telemetry depending on whether verified ground-truth labels are present:

| Metric Category | Telemetry / Output | Unlabeled Data Setting | Verified Labeled Setting |
| :--- | :--- | :---: | :---: |
| **Statistical Telemetry** | Score Distribution (Min, Median, Mean, P90, P95, P99, Max, Std) | **Reported** | **Reported** |
| **Operational Rate** | Flagged Alert Rate (% of transactions flagged at $T^*$) | **Reported** | **Reported** |
| **Threshold Lineage** | Quantile cutoff mode & validation rationale | **Reported** | **Reported** |
| **Discriminative Power** | PR-AUC (Average Precision) | **None (Uncomputable)** | **Reported (Primary)** |
| **Ranking Power** | ROC-AUC | **None (Uncomputable)** | **Reported** |
| **Classification Accuracy** | Confusion Matrix (TN, FP, FN, TP) | **None (Uncomputable)** | **Reported** |
| **Operational Quality** | Precision, Recall, Specificity, F1 at $T^*$ | **None (Uncomputable)** | **Reported** |
| **Constrained Recall** | Recall achieved at Validation $\text{FPR} \le 1.0\%$ | **None (Uncomputable)** | **Reported** |
| **Resource Telemetry** | Latency (Mean, P95, P99 ms) & Model Memory (KB) | **Reported** | **Reported** |

---

## 5. Execution Preconditions & Gating Criteria

Before initiating model fitting for the controlled experiment, the engineer must verify:

1. [ ] **Schema Conformance:** Data verified against `configs/native_feature_schema.yaml`.
2. [ ] **Causality Verified:** All rolling features (velocity, travel, Z-scores) use strictly historical events ($T < T_{\text{tx}}$).
3. [ ] **Label Transparency:** If unlabelled, `has_verified_labels` is set to `False` and classification metrics are masked.
4. [ ] **Cold-Start Validated:** Zero accounts cause division-by-zero or crash on missing profile baselines.
5. [ ] **Isolation Verified:** Model weights, thresholds, and scalers are saved separately from raw data.
