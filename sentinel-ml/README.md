# SENTINEL AI // Machine Learning Subsystem (`sentinel-ml`)
**Native Unsupervised Anomaly Detection & Supervised Fraud Risk Research**

The `sentinel-ml` project provides machine learning intelligence for the SENTINEL AI fraud defense ecosystem. It encompasses two distinct components designed with strict statistical honesty and operational separation:
1. **Sentinel-Native Anomaly Detection Microservice**: Unsupervised, low-latency ($<0.5\text{ ms}$) HTTP inference service for live integration with the Java desktop application.
2. **Supervised Research Benchmark**: High-capacity gradient-boosted models trained on the 590K-transaction IEEE-CIS dataset for evaluation and future partner-pilot onboarding.

---

## 🏛️ Architecture: Two Distinct ML Disciplines

```
+---------------------------------------------------------------------------------------------------+
|                                      SENTINEL ML SUBSYSTEM                                        |
+---------------------------------------------------------------------------------------------------+
|                                                                                                   |
|  1. RUNTIME NATIVE ANOMALY ADVISORY                    2. SUPERVISED RESEARCH BENCHMARK           |
|  - Microservice: src/inference/server.py (port 8000)   - Research: src/models/train_xgboost.py    |
|  - Framework: Python standard-library http.server      - Dataset: IEEE-CIS (590K records)         |
|  - Features: 9-feature Sentinel-Native vector          - Features: 433 engineered features        |
|  - Models: Robust Statistical (MAD) & Isolation Forest - Algorithms: GPU XGBoost, LightGBM        |
|  - Contract: v1.0.0 (Schema v2.0.0)                    - Performance: Test ROC-AUC > 0.90         |
|  - Role: Live non-authoritative forensic advisory      - Role: Benchmark & pilot partner baseline |
|                                                                                                   |
+---------------------------------------------------------------------------------------------------+
```

---

## 🚀 1. Runtime Native ML Microservice

The live microservice exposes contract-validated endpoints over loopback (`127.0.0.1:8000`):
- **`GET /health`**: Health status, uptime, and loaded model registry.
- **`POST /v1/predict`**: Bounded, schema-validated anomaly prediction.
- **`GET /v1/models`**: Detailed registry metadata and operating thresholds.

### Native 9-Feature Schema (Schema v2.0.0)
Conforms strictly to `configs/native_feature_schema.yaml` and `docs/NATIVE_ML_INFERENCE_CONTRACT.md`:
1. `amount`: Transaction amount ($[0.01, 1000000.0]$).
2. `amount_zscore`: Standardized deviation from cardholder baseline ($[-5.0, 50.0]$).
3. `tx_velocity_60s`: Sliding-window transaction count ($[1.0, 1000.0]$).
4. `is_vpn_tor`: Binary flag ($1.0$ for Tor/VPN proxy, $0.0$ for direct).
5. `device_trust_match`: Device integrity code ($1.0$ trusted, $0.0$ unrecognized, $-1.0$ unseasoned).
6. `impossible_travel_flag`: Transit velocity violation flag ($1.0$ violation, $0.0$ normal).
7. `card_network_code`: $1=\text{Visa}, 2=\text{Mastercard}, 3=\text{Amex}, 4=\text{Discover}, 0=\text{Other}$.
8. `utc_hour_of_day`: UTC hour ($[0.0, 23.0]$).
9. `utc_day_of_week`: UTC day ($[1.0, 7.0]$).

### Active Models & Formulations
- **`RobustStatisticalAnomalyDetector`**: Non-parametric Median Absolute Deviation (MAD) continuous scaling plus discrete penalty weights. Normalizes raw score via logistic sigmoid centered at $\tau = 7.5248$ (scale $s = 2.0$).
- **`IsolationForestAnomalyDetector`**: 200-tree recursive partitioning ensemble. Normalizes inverted average path length via logistic sigmoid centered at $\tau = 0.5614$ (scale $s = 0.05$).

### Advisory Classification Tiers
- `[0.00, 0.40)`: **NORMAL** (Standard clean baseline traffic)
- `[0.40, 0.70)`: **ELEVATED** (Approaching top 5% outlier behavior)
- `[0.70, 1.00]`: **HIGH ANOMALY** (Extreme top 1% multi-attribute outlier)

---

## 🔬 2. Supervised Benchmark Pipeline (IEEE-CIS)

- **Dataset**: IEEE-CIS Fraud Detection (590,540 transactions, 433 features).
- **Split Strategy**: Chronological 70% Train, 15% Validation, 15% Held-Out Test.
- **Hardware Acceleration**: NVIDIA CUDA-accelerated histogram gradient boosting.
- **Evaluation Performance**:
  - **Validation ROC-AUC**: `0.92409` | **Validation PR-AUC**: `0.61347`
  - **Held-Out Test ROC-AUC**: `0.90183` | **Held-Out Test PR-AUC**: `0.54809`
  - **Operating Threshold**: $T^* = 0.17955$ (tuned for $\text{FPR} \le 1.0\%$).
- **Saved Artifacts**:
  - `artifacts/sentinel_xgboost_baseline.json`: Native XGBoost weights.
  - `artifacts/preprocessor_state.json`: Category mappings and 433-feature state.
  - `artifacts/evaluation_report.json`: Comprehensive metrics and confusion matrices.

---

## 📁 Repository Structure

```text
sentinel-ml/
├── configs/               # Feature schema (native_feature_schema.yaml) and configs
├── artifacts/             # Trained models (robust_statistical_detector.json, isolation_forest.joblib)
├── src/
│   ├── features/          # Native feature extraction & validation (native_features.py)
│   ├── inference/         # HTTP server (server.py) and contract enforcement (contract.py)
│   ├── models/            # Baseline models (train_anomaly_baselines.py, train_xgboost.py)
│   ├── ingestion/         # Dispute and ledger ingestion pipelines
│   └── evaluation/        # PR-AUC, ROC-AUC, threshold optimization
├── tests/                 # 188 Unit, safety, contract, and pipeline assurance tests
└── docs/                  # Comprehensive architecture specifications & reports
```

---

## 🧪 Verification & Execution

### 1. Run Complete Python Test Suite (188 Tests)
```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```
**Expected Outcome**: 188 / 188 PASS (100%).

### 2. Run the Native Inference Microservice Manually
```powershell
.venv\Scripts\python.exe src/inference/server.py --port 8000
```
- Health Check: `curl http://127.0.0.1:8000/health`
- Model Info: `curl http://127.0.0.1:8000/v1/models`
