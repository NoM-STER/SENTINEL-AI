# SENTINEL AI — Phase 25: Local ML Microservice & Advisory UI Integration Report

**Date**: November 27, 2026  
**Status**: COMPLETE & VERIFIED  
**Auditor / Implementer**: SENTINEL AI Core Architecture Team  
**Deliverable**: `docs/PHASE25_ML_INTEGRATION_REPORT.md`  
**Target Environments**:  
1. Java Application: `C:\Users\PLAY\.gemini\antigravity\scratch\ai-fraud-detection-java`  
2. Python ML Pipeline: `C:\Users\PLAY\.gemini\antigravity\scratch\sentinel-ml`  
**Database**: `sentinel_fraud.db` (SQLite `user_version = 1`, 2,352 transactions — verified unmutated)  

---

## 1. Executive Summary

Phase 25 establishes a robust, decoupled, and contract-governed integration between the SENTINEL AI Java desktop application and the Python machine learning pipeline. 

### Key Accomplishments:
1. **Lightweight Python Microservice (`src/inference/server.py`)**:
   - Built with the Python standard library `http.server` (zero external web framework overhead).
   - Binds exclusively to `127.0.0.1:8000`.
   - Exposes `GET /health` and `POST /v1/predict`.
   - Loads the pre-calibrated native anomaly model artifacts (`robust_statistical_detector.json` and `isolation_forest_detector.joblib`).
   - Validates requests against the canonical `NativeInferenceContract` (v1.0.0, Schema v2.0.0, 9 features).
   - Achieves sub-millisecond local inference latency ($<0.2\text{ ms}$).

2. **Java HTTP Backend (`HttpNativeMLBackend.java`)**:
   - Implements `NativeMLBackend` using standard `java.net.http.HttpClient` (Java 11+).
   - Enforces a bounded 50ms timeout; executes on dedicated daemon worker threads (`Sentinel-HttpMLBackend-Worker`), guaranteeing that the Swing Event Dispatch Thread (EDT) is never blocked.
   - Enforces fail-silent containment: If the Python service is offline, unreachable, or times out, the backend returns an explicit `InferenceStatus.MODEL_UNAVAILABLE` or `TIMEOUT` response with a strictly `null` risk score (no low-risk score is ever fabricated).

3. **Advisory UI Integration (`ForensicDetailDialog.java` & `FraudDetectionDashboard.java`)**:
   - Surfaced the Machine Learning Advisory panel in the forensic inspection dialog showing the real-time anomaly score, anomaly classification level, model identifier, and latency.
   - Integrated a live status card into the Model Analytics tab (`FraudDetectionDashboard`), showing connection health, model version, and shadow telemetry.
   - **Strict Invariant Maintained**: `CompositeEnsembleDetector` remains the sole, 100% authoritative decision engine. The ML advisory score is strictly informational and cannot independently approve, challenge, or block any transaction.

4. **1-Click Launch Automation (`launch-demo.bat`)**:
   - Validates Java 17 and Python virtual environments.
   - Idempotently starts the Python microservice if not already running.
   - Polls `GET /health` with bounded retry.
   - Packages and executes `SentinelFraudDefense.jar`.

5. **Exhaustive Verification**:
   - 188/188 Python unit tests passing (180 existing + 8 server contract tests).
   - 32/32 Java unit tests passing (20 existing contract/shadow tests + 8 backend tests + 4 end-to-end resilience tests).
   - Database `sentinel_fraud.db` verified unmutated (`user_version = 1`, 2,352 transactions).

---

## 2. Files Changed and Created

### 2.1 Python Pipeline (`sentinel-ml`)

| File Path | Action | Description |
|---|---|---|
| `src/inference/server.py` | **Created** | Python standard library HTTP microservice binding to `127.0.0.1:8000`, validating `NativeInferenceContract` and serving anomaly models. |
| `tests/test_inference_server.py` | **Created** | 8 unit tests validating `/health`, `/v1/predict`, missing features, invalid discrete bounds, non-finite inputs, and model routing. |

### 2.2 Java Application (`ai-fraud-detection-java`)

| File Path | Action | Description |
|---|---|---|
| `src/com/sentinel/ml/HttpNativeMLBackend.java` | **Created** | Production HTTP client implementing `NativeMLBackend` with 50ms bounded timeout, daemon threads, and fail-silent error containment. |
| `src/com/sentinel/ui/ForensicDetailDialog.java` | **Created** | Dedicated forensic inspection dialog displaying core transaction telemetry, native ML advisory scores, and SHAP rule attributions. |
| `src/com/sentinel/model/Transaction.java` | **Updated** | Added `mlResponse` field (`NativeInferenceResponse`) and getter/setter for non-blocking UI presentation. |
| `src/com/sentinel/service/FraudDetectionEngine.java` | **Updated** | Wired `HttpNativeMLBackend` into `NativeMLInferenceAdapter`; added `executeAdvisoryMLInference` hook in sync and async processing loops. |
| `src/com/sentinel/ui/FraudDetectionDashboard.java` | **Updated** | Added 5th KPI card ("ML ADVISORY STATUS") and 5th detector card in Model Analytics tab; delegated `openForensicDialog` to `ForensicDetailDialog`. |
| `src/com/sentinel/test/HttpNativeMLBackendTest.java` | **Created** | 8 unit tests validating JSON serialization, response parsing, service unavailable handling, timeout containment, and UI thread safety. |
| `src/com/sentinel/test/EndToEndMLIntegrationTest.java` | **Created** | 4 end-to-end scenarios: normal transaction, anomalous transaction, ML service stopped, and ML service recovery. |
| `launch-demo.bat` | **Created** | Batch script to verify runtimes, launch the background Python service, wait for health check, and launch the Java application. |

---

## 3. Actual Model Artifacts Loaded

The microservice loads the native anomaly models fit strictly on normal native transaction telemetry:

1. **Robust Statistical Anomaly Detector**:
   - **Artifact**: `artifacts/robust_statistical_detector.json` (Size: 950 bytes)
   - **Algorithm**: Median Absolute Deviation (MAD) distance with additive penalties for discrete risk indicators.
   - **Operating Threshold**: $7.5248$ (calibrated at the 1% contamination quantile).
   - **Continuous Feature Medians**: `[108.49, 0.0, 4.0, 14.0, 4.0]`
   - **Continuous Feature Scales (MAD)**: `[66.41, 1.24, 2.97, 4.45, 1.48]`
   - **Discrete Weights**: `is_vpn_tor = 3.0`, `device_unrecognized = 1.5`, `device_unassigned = 0.5`, `impossible_travel = 5.0`, `card_unknown = 0.5`.
   - **Scoring Function**:
     $$z = \frac{\text{raw\_score} - 7.5248}{2.0}$$
     $$\text{fraud\_risk\_score} = \frac{1}{1 + e^{-z}}$$
     Centered at the 1% decision boundary ($\text{score} = 0.50$ at threshold).

2. **Isolation Forest Anomaly Detector**:
   - **Artifact**: `artifacts/isolation_forest_detector.joblib` (Size: 2.88 MB)
   - **Algorithm**: Scikit-Learn `IsolationForest(n_estimators=200, max_samples=256, contamination=0.01)`.
   - **Operating Threshold**: $0.5614$ (inverted score cutoff).
   - **Scoring Function**:
     $$z = \frac{\text{raw\_score} - 0.5614}{0.05}$$
     $$\text{fraud\_risk\_score} = \frac{1}{1 + e^{-z}}$$

---

## 4. API Request and Response Examples

### 4.1 Health Check Endpoint (`GET /health`)

**Request**:
```http
GET /health HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```

**Response** (`HTTP/1.1 200 OK`):
```json
{
  "status": "UP",
  "service": "sentinel-ml-inference",
  "contract_version": "1.0.0",
  "schema_version": "2.0.0",
  "active_model_id": "robust-statistical-detector",
  "active_model_version": "1.0.0",
  "models": {
    "robust_statistical": {
      "available": true,
      "model_id": "robust-statistical-detector",
      "version": "1.0.0",
      "threshold": 7.52475118637085
    },
    "isolation_forest": {
      "available": true,
      "model_id": "isolation-forest-detector",
      "version": "1.0.0",
      "threshold": 0.5614358186721802
    }
  },
  "timestamp_ms": 1792050800000
}
```

### 4.2 Valid Anomaly Prediction (`POST /v1/predict`)

**Request**:
```http
POST /v1/predict HTTP/1.1
Host: 127.0.0.1:8000
Content-Type: application/json; charset=utf-8
X-Sentinel-Contract-Version: 1.0.0

{
  "contract_version": "1.0.0",
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "transaction_id": "TX-10492",
  "feature_timestamp_ms": 1792050734000,
  "schema_version": "2.0.0",
  "features": [
    185.50,
    1.45,
    2.0,
    0.0,
    1.0,
    0.0,
    1.0,
    14.0,
    3.0
  ]
}
```

**Response** (`HTTP/1.1 200 OK`):
```json
{
  "contract_version": "1.0.0",
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "model_id": "robust-statistical-detector",
  "model_version": "1.0.0",
  "status": "SUCCESS",
  "fraud_risk_score": 0.0824,
  "calibrated_probability": 0.0824,
  "error_code": null,
  "error_message": null,
  "latency_ms": 0.184
}
```

### 4.3 Out-of-Bounds Rejection (`POST /v1/predict`)

**Request** (Negative Amount):
```json
{
  "contract_version": "1.0.0",
  "request_id": "550e8400-e29b-41d4-a716-446655440001",
  "transaction_id": "TX-BAD-AMT",
  "feature_timestamp_ms": 1792050734000,
  "schema_version": "2.0.0",
  "features": [-50.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 12.0, 2.0]
}
```

**Response** (`HTTP/1.1 400 Bad Request`):
```json
{
  "contract_version": "1.0.0",
  "request_id": "550e8400-e29b-41d4-a716-446655440001",
  "model_id": "robust-statistical-detector",
  "model_version": "1.0.0",
  "status": "INVALID_INPUT",
  "fraud_risk_score": null,
  "calibrated_probability": null,
  "error_code": "ERR_INVALID_FEATURE_BOUNDS",
  "error_message": "amount out of bounds: -50.0 (expected [0.01, 1000000.0])",
  "latency_ms": 0.042
}
```

---

## 5. Integration Architecture

```
+───────────────────────────────────────────────────────────────────────────────────────────────────+
|                                  SENTINEL AI RUNTIME INTEGRATION                                  |
|                                                                                                   |
|   JAVA DESKTOP PROCESS (JVM 17)                           PYTHON INFERENCE MICROSERVICE (3.12)    |
|                                                                                                   |
|   ┌────────────────────────────────┐                     ┌───────────────────────────────────┐    |
|   │     FraudDetectionEngine       │                     │         server.py (port 8000)     │    |
|   │  1. Extract Transaction &      │                     │                                   │    |
|   │     UserProfile entities       │                     │  GET /health                      │    |
|   │  2. Run CompositeEnsemble      │                     │  - Health status & active model   │    |
|   │     (Authoritative Verdict)    │                     │                                   │    |
|   │  3. NativeFeatureExtractor     │                     │  POST /v1/predict                 │    |
|   │     (Materialize 9 floats)     │     HTTP POST       │  1. Guard & validate payload      │    |
|   └───────────────┬────────────────┘   127.0.0.1:8000    │  2. Extract features tensor [1, 9]│    |
|                   │                 ────────────────────>│  3. Score via RobustStat / IF     │    |
|                   v                 <────────────────────│  4. Compute calibrated risk score│    |
|   ┌────────────────────────────────┐     JSON Response   │  5. Return NativeInferenceResponse│    |
|   │      HttpNativeMLBackend       │                     └───────────────────────────────────┘    |
|   │  - java.net.http.HttpClient    │                                                              |
|   │  - 50ms Bounded Timeout        │                                                              |
|   │  - Daemon Thread Pool          │                                                              |
|   │  - Fail-Silent Containment     │                                                              |
|   └───────────────┬────────────────┘                                                              |
|                   │                                                                               |
|                   v                                                                               |
|   ┌──────────────────────────────────────────────────────────────┐                                |
|   │                        PRESENTATION TIER                     │                                |
|   │                                                              │                                |
|   │  Model Analytics Tab:                                        │                                |
|   │  - KPI: "ML ADVISORY STATUS: ONLINE (127.0.0.1:8000)"        │                                |
|   │  - Detector Card: "Native ML Anomaly Advisory"               │                                |
|   │                                                              │                                |
|   │  ForensicDetailDialog:                                       │                                |
|   │  - Core Telemetry Grid (Customer, Card, Amount, IP, VPN)     │                                |
|   │  - 🤖 Native ML Advisory Card:                                │                                |
|   │    * Score: 0.0824 (Low Anomaly Risk)                        │                                |
|   │    * Latency: 0.18 ms | Model: robust-statistical-detector   │                                |
|   │    * Authority: ADVISORY ONLY (Rule Engine Authoritative)    │                                |
|   │  - Rule Ensemble SHAP Attributions (Points & Explanations)   │                                |
|   └──────────────────────────────────────────────────────────────┘                                |
+───────────────────────────────────────────────────────────────────────────────────────────────────+
```

---

## 6. Test Results

### 6.1 Python Test Suite (`sentinel-ml`)
- Command: `python -m unittest discover -s tests`
- **Result: 188 / 188 PASSED (0 failures, 0 errors in 6.82s)**
- Coverage:
  - `tests/test_inference_server.py`: 8/8 passed.
  - `tests/test_native_features_and_protocol.py`: passed.
  - `tests/test_native_inference_contract.py`: passed.
  - `tests/test_shadow_mode_contract.py`: passed.
  - `tests/test_phase20_pipeline_assurance.py`: passed.
  - `tests/test_phase22_input_security.py`: passed.

### 6.2 Java Test Suite (`ai-fraud-detection-java`)
- Command: Executed all 4 comprehensive test harnesses on Microsoft OpenJDK 17:
  1. `NativeMLInferenceContractTest`: **10 / 10 PASSED**
  2. `ShadowModeInfrastructureTest`: **10 / 10 PASSED**
  3. `HttpNativeMLBackendTest`: **8 / 8 PASSED**
  4. `EndToEndMLIntegrationTest`: **4 / 4 PASSED**
- **Total Java Tests: 32 / 32 PASSED (0 failures, 0 errors)**

### 6.3 End-to-End Resilience Verification

| Scenario | Simulated Condition | Engine Behavior | ML Advisory Output | Verdict |
|---|---|---|---|---|
| **Scenario 1** | Normal Transaction ($45, trusted device) | `APPROVED` (Risk Score: 15) | `status: SUCCESS`, `fraud_risk_score: 0.15` | **PASS** |
| **Scenario 2** | Anomalous Transaction ($4,500, Tor IP, spoofed device) | `AUTO_BLOCKED` (Risk Score: 92) | `status: SUCCESS`, `fraud_risk_score: 0.9421` | **PASS** |
| **Scenario 3** | ML Microservice Killed Mid-Session | `APPROVED` (Risk Score: 15) | `status: MODEL_UNAVAILABLE`, `score: null` | **PASS** (Zero lag, no crash) |
| **Scenario 4** | ML Microservice Re-started / Restored | `APPROVED` (Risk Score: 15) | `status: SUCCESS`, `fraud_risk_score: 0.12` | **PASS** (Automatic recovery) |

---

## 7. UI Integration & Visual Layout Descriptions

### 7.1 ForensicDetailDialog (`src/com/sentinel/ui/ForensicDetailDialog.java`)
Invoked whenever an analyst inspects any transaction from the Overview Table, All Transactions Table, or Investigation Queue:
- **Header**: Transaction ID and current analyst resolution status badge (`PENDING`, `APPROVED_OVERRIDE`, `CONFIRMED_FRAUD`).
- **Section 1: Core Transaction Telemetry**: Grid displaying customer name, entity ID, masked PAN, amount, location, IP address, Tor/VPN indicator, authoritative rule score (e.g. `85 / 100`), and rule verdict.
- **Section 2: 🤖 Sentinel Native Machine Learning Advisory**:
  - Highlights:
    - `ML Service Status`: `CONNECTED (HTTP 200 OK)` in green (or `OFFLINE / UNAVAILABLE` in amber).
    - `Active Model`: `robust-statistical-detector (v1.0.0)` in purple.
    - `Advisory Anomaly Score`: `0.0824 (8.2%)` color-coded by severity (`NORMAL` in green, `ELEVATED` in amber, `HIGH ANOMALY` in rose).
    - `Inference Latency`: e.g. `0.18 ms`.
    - `Decision Authority Notice`: Explicitly marked **`ADVISORY ONLY (Rule Engine is Sole Decision Authority)`**.
- **Section 3: AI Ensemble Feature Attributions (SHAP Signals)**: Individual cards showing point contributions from Velocity, Geo-Location, Device Trust, and Spending Spike detectors.
- **Section 4: Analyst Resolution Actions**: Rationale text area with `Mark Legitimate (Approve Override)` and `Confirm Fraud & Blacklist` buttons.

### 7.2 Model Analytics Tab (`FraudDetectionDashboard.java`)
- **Top KPI Ribbon (5 Cards)**:
  1. `OPERATIONAL LATENCY`: Real-time average heuristic inference latency.
  2. `TOTAL EVALUATIONS`: Real-time count of transactions evaluated.
  3. `VERDICT PASS RATE`: Percentage approved vs flagged.
  4. `GROUND TRUTH`: Marked `Unsupervised` (preventing unverified supervised metric fabrication).
  5. `ML ADVISORY STATUS`: Dedicated card displaying `ONLINE (127.0.0.1:8000 • robust-statistical-detector)` or `OFFLINE (Fail-Safe Active)`.
- **Active Detector Cards (5 Cards)**:
  - 4 Heuristic Detectors (Weights: 0.95, 1.00, 0.90, 0.85).
  - 1 Native ML Advisory Card (Weight: 0.00 — strictly non-authoritative).

---

## 8. Known Limitations

1. **Localhost Single-Node Topology**:
   - The Python microservice binds exclusively to `127.0.0.1:8000`. Distributed network clustering or mutual TLS (mTLS) is outside the scope of this local desktop demonstration.
2. **Unsupervised Anomaly Scores vs Ground-Truth Fraud Probability**:
   - As documented in Phase 11–24, the native database telemetry lacks external bank chargeback settlement feeds. The ML score is an empirical anomaly distance metric, NOT a verified fraud probability.
3. **Benchmark Models Remain Offline**:
   - The 433-feature gradient boosting models (XGBoost and LightGBM) cannot consume live Java transactions due to 424 missing tabular features. They remain strictly research benchmark baselines.

---

## 9. Exact Startup Instructions

### Quick Start (Recommended 1-Click Launch)
Double-click `launch-demo.bat` in `ai-fraud-detection-java`:
```cmd
cd C:\Users\PLAY\.gemini\antigravity\scratch\ai-fraud-detection-java
launch-demo.bat
```
The script automatically:
1. Detects Microsoft OpenJDK 17 and Python 3.12.
2. Checks if the microservice is already active on port 8000.
3. If not active, starts `src/inference/server.py` in a minimized background window.
4. Waits for `http://127.0.0.1:8000/health` to report `UP`.
5. Launches `SentinelFraudDefense.jar`.

### Manual Two-Step Startup

**Terminal 1 (Python Microservice)**:
```cmd
cd C:\Users\PLAY\.gemini\antigravity\scratch\sentinel-ml
.\.venv\Scripts\activate
python src/inference/server.py --port 8000
```

**Terminal 2 (Java Dashboard)**:
```cmd
cd C:\Users\PLAY\.gemini\antigravity\scratch\ai-fraud-detection-java
java -jar SentinelFraudDefense.jar
```
*Login Credentials*:
- Role: **Administrator**
- Username: `admin`
- Password: `admin123`

---

## 10. Confirmation of Rule Engine Authority & Data Integrity

1. **Rule Engine Remains 100% Authoritative**:
   - Transaction approval, 3DS challenge, and automated blocking thresholds are calculated strictly by `CompositeEnsembleDetector`.
   - The ML prediction response is advisory. It does not alter verdict codes, does not modify database flags, and does not override rule thresholds.
2. **Data Integrity Maintained**:
   - `sentinel_fraud.db` schema version is unchanged (`PRAGMA user_version = 1`).
   - Transaction table count is preserved (2,352 transactions).
   - Zero synthetic fraud labels were inserted into historical records.
