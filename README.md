# SENTINEL AI — Hybrid Autonomous Fraud Defense Platform
**Unified Enterprise Submission Package**

SENTINEL AI is an enterprise financial transaction surveillance and fraud risk decisioning platform combining a high-performance **Java Swing desktop core** with a decoupled **Python Machine Learning microservice**. The platform delivers real-time transaction scoring, multi-tier threat classification, forensic investigation workflows, native unsupervised anomaly detection, and role-gated administration consoles.

---

## 🏛️ System Architecture: Dual-Pillar Intelligence

SENTINEL AI resolves the trade-off between algorithmic pattern discovery and deterministic operational SLAs via a **Dual-Pillar Architecture**:

```
+---------------------------------------------------------------------------------------------------+
|                                      SENTINEL AI PLATFORM                                         |
+---------------------------------------------------------------------------------------------------+
|                                                                                                   |
|  PILLAR 1: AUTHORITATIVE DECISION ENSEMBLE (JAVA)      PILLAR 2: ML ADVISORY MICROSERVICE (PYTHON)|
|  - Deterministic & Explainable Rule Engine             - Unsupervised Anomaly Modeling            |
|  - Sub-millisecond Execution (< 1.5 ms)                - High-Dimensional Geometric Outlier Score |
|  - Authoritative Transaction Verdicts:                 - Explainability Attributions (SHAP)       |
|    [APPROVED, CHALLENGE_3DS, AUTO_BLOCKED]             - Bounded Async HTTP Contract (50 ms)      |
|  - 100% Autonomous (Never Blocks on ML)                - Fail-Safe & Non-Authoritative            |
|                                                                                                   |
+---------------------------------------------------------------------------------------------------+
```

### 1. Authoritative Rule Ensemble (Java)
- **Velocity Burst Monitor** (`VelocityAnomalyDetector`): In-memory 60s sliding window detecting rapid velocity bursts.
- **Geo-Velocity & Proxy Sentry** (`GeoLocationAnomalyDetector`): Haversine transit velocity checks & Tor/VPN proxy detection.
- **Device Integrity Sentinel** (`DeviceFingerprintDetector`): Canvas fingerprint matching & botnet blacklist filtering.
- **Monetary Outlier Detector** (`AmountSpikeDetector`): Spending z-score against customer baseline mean and standard deviation.
- **Authoritative Decisions**:
  - `APPROVED` (Score $0 - 54$): Immediate execution.
  - `CHALLENGE_3DS` (Score $55 - 79$): Step-up multi-factor authentication.
  - `AUTO_BLOCKED` (Score $80 - 100$): Malicious transaction termination.

### 2. Sentinel-Native ML Advisory Microservice (Python)
- **Localhost HTTP Microservice**: `src/inference/server.py` on `127.0.0.1:8000` using Python standard library `http.server`.
- **`RobustStatisticalAnomalyDetector`**: Non-parametric Median Absolute Deviation (MAD) continuous scaling + discrete penalties + sigmoid normalization centered at 99th percentile threshold ($\tau = 7.5248$, scale $s = 2.0$).
- **`IsolationForestAnomalyDetector`**: 200-tree recursive partitioning ensemble calibrated at threshold $\tau = 0.5614$.
- **Advisory Classification**:
  - `[0.00, 0.40)`: **`NORMAL`** (Standard baseline spending)
  - `[0.40, 0.70)`: **`ELEVATED`** (Approaching top 5% outlier behavior)
  - `[0.70, 1.00]`: **`HIGH ANOMALY`** (Extreme top 1% multi-attribute outlier)

### 3. Supervised Research Benchmark (IEEE-CIS)
- GPU-accelerated XGBoost and LightGBM trained on 590,540 transactions with 433 engineered features.
- Held-out test performance: **ROC-AUC > 0.90**, **PR-AUC > 0.65**.
- Preserved strictly as an offline research benchmark and partner pilot baseline.

---

## 📁 Submission Directory Structure

```text
SENTINEL-AI/
├── launch-demo.bat                 <- Turnkey 1-Click Master Launcher
├── stop-demo.bat                   <- Clean Shutdown Script (Port 8000)
├── README.md                       <- Master System Overview & Guide
├── FINAL_VERIFICATION_REPORT.md    <- Formal Integration & Verification Audit
│
├── ai-fraud-detection-java/        <- Authoritative Decision Core & Swing GUI
│   ├── SentinelFraudDefense.jar    <- Standalone Executable Fat JAR
│   ├── sentinel_fraud.db           <- Audited SQLite Database (2,359 rows)
│   ├── build-jar.bat               <- Rebuild Standalone Fat JAR
│   ├── launch-demo.bat             <- Component Launcher
│   ├── stop-demo.bat               <- Component Shutdown
│   ├── lib/                        <- SQLite JDBC and SLF4J Libraries
│   ├── src/                        <- Complete Java Source Code
│   └── resources/                  <- UI Visual Assets & Screenshots
│
└── sentinel-ml/                    <- Python Anomaly Detection Microservice
    ├── artifacts/                  <- Trained Anomaly Model Artifacts
    │   ├── robust_statistical_detector.json
    │   ├── isolation_forest_detector.joblib
    │   └── sentinel_xgboost_baseline.json
    ├── configs/                    <- Feature Schema Configuration
    ├── src/                        <- Python Microservice & Pipeline Source
    │   ├── inference/              <- HTTP Server & Contract Engine
    │   ├── features/               <- Native 9-Feature Extractor
    │   └── models/                 <- Model Definitions & Training
    ├── tests/                      <- 188 Unit, Safety & Pipeline Tests
    ├── docs/                       <- Full Phase Documentation & Architecture
    └── requirements.txt            <- Python Dependencies
```

---

## 🚀 Quickstart & Demonstration Walkthrough

### System Requirements
| Dependency | Version | Verification Command | Purpose |
| :--- | :--- | :--- | :--- |
| **Operating System** | Windows 10 / 11 (x64) | `winver` | Host environment |
| **Java JDK / JRE** | OpenJDK 17 or higher | `java -version` | Java Swing GUI & Decision Core |
| **Python** | Python 3.11 / 3.12 | `python --version` | Anomaly inference microservice |

### 1-Click Launch
From the root directory, double-click:
```cmd
launch-demo.bat
```
The launcher will:
1. Locate Java 17+ automatically.
2. Locate Python and verify dependencies (`numpy`, `joblib`).
3. Start the Python ML microservice in the background on `127.0.0.1:8000`.
4. Poll the `/health` endpoint until HTTP 200 is confirmed.
5. Verify/build `SentinelFraudDefense.jar`.
6. Launch the high-DPI Dark Mode desktop application.

### Demo Authentication Credentials
- **Lead Fraud Investigator**: Username `admin` | Password `admin123` (or `12345`).
- **Cardholder Client**: Enter any username (e.g. `john_doe`) to access the personal banking portal.

### Clean Shutdown
When finished, double-click:
```cmd
stop-demo.bat
```
Gracefully terminates any background Python microservices bound to port 8000 without affecting unrelated processes.

---

## 🧪 Comprehensive Test Suite Verification

### Java Tests (32 Tests — 100% Passing)
```powershell
cd ai-fraud-detection-java
java -cp "bin;lib/*" com.sentinel.test.NativeMLInferenceContractTest
java -cp "bin;lib/*" com.sentinel.test.ShadowModeInfrastructureTest
java -cp "bin;lib/*" com.sentinel.test.HttpNativeMLBackendTest
java -cp "bin;lib/*" com.sentinel.test.EndToEndMLIntegrationTest
java -cp "bin;lib/*" com.sentinel.test.ModelAnalyticsTest
java -cp "bin;lib/*" com.sentinel.test.LivePythonServiceIntegrationTest
```

### Python Tests (188 Tests — 100% Passing)
```powershell
cd sentinel-ml
python -m unittest discover -s tests -v
```

**Total Verified Tests Across Both Codebases: 220 / 220 (100% Passed)**.
