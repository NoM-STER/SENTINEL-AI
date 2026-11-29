# SENTINEL AI // Autonomous Fraud Defense System
**Enterprise Transaction Surveillance & Dual-Pillar Hybrid Risk Intelligence**

SENTINEL AI is an enterprise-grade financial transaction surveillance and fraud risk decisioning platform combining a high-performance **Java Swing desktop core** with a decoupled **Python Machine Learning microservice**. The system provides real-time scoring, multi-tier threat classification, forensic investigation workflows, native unsupervised anomaly scoring, and role-gated administration consoles.

---

## 🏛️ System Architecture: Dual-Pillar Intelligence

SENTINEL AI operates a **Dual-Pillar Architecture** that resolves the fundamental conflict between algorithmic pattern discovery and deterministic operational SLAs:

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

### Pillar 1: Authoritative Decision Ensemble (Java Core)
The active evaluation engine employs a deterministic, multi-signal **heuristic and statistical ensemble** (`CompositeEnsembleDetector`). Each incoming financial transaction is evaluated concurrently across four independent detection modules:

| Detector | Component | Analytical Methodology | Decision Contribution |
| :--- | :--- | :--- | :--- |
| **Velocity Anomaly** | `VelocityAnomalyDetector` | In-memory 60-second sliding-window deque per user card | Flags card-testing scripts and high-frequency automated bursts (>3 tx/min) |
| **Geo-Velocity & Proxy** | `GeoLocationAnomalyDetector` | Haversine spherical distance calculation between sequential transaction locations & Tor/VPN exit node IP matching | Identifies physically impossible transit velocities (<30 min origin jumps) and anonymized network tunnels |
| **Device Integrity** | `DeviceFingerprintDetector` | Canvas mutation fingerprint hash comparison against trusted user profile and blacklisted bot cluster database | Detects emulator spoofing, hardware tampering, and botnet device signatures |
| **Monetary Outlier** | `AmountSpikeDetector` | Mathematical standard deviation z-score: $z = \frac{\text{Amount} - \mu}{\sigma}$ against the cardholder's baseline mean | Flags sudden statistical anomalies ($z \ge 3.0$ severe spike, $z \ge 1.8$ elevated) |

#### Decision Fusion & Risk Thresholds
Scores from individual detectors are weighted and normalized into an authoritative composite risk index ($0 - 100$):
- **APPROVED** ($\text{Risk} < 55$): Transaction processed cleanly.
- **CHALLENGE_3DS** ($55 \le \text{Risk} < 80$): Stepped up for biometric or multi-factor SMS verification.
- **AUTO_BLOCKED** ($\text{Risk} \ge 80$): Immediate execution termination to prevent capital loss.

### Pillar 2: Sentinel-Native ML Advisory Microservice (Python)
The asynchronous Python microservice (`src/inference/server.py`) binds strictly to `127.0.0.1:8000` using standard library `http.server`. It evaluates transactions against baseline empirical distributions:
- **`RobustStatisticalAnomalyDetector`**: Non-parametric Median Absolute Deviation (MAD) distance + discrete risk penalties + sigmoid normalization centered at 99th percentile threshold ($\tau = 7.5248$).
- **`IsolationForestAnomalyDetector`**: 200-tree ensemble scoring inverted recursive partition path length, calibrated at threshold $\tau = 0.5614$.
- **Advisory Classification**:
  - `[0.00, 0.40)`: **NORMAL** (Standard baseline spending)
  - `[0.40, 0.70)`: **ELEVATED** (Approaching top 5% outlier behavior)
  - `[0.70, 1.00]`: **HIGH ANOMALY** (Extreme top 1% multi-attribute outlier)

> [!IMPORTANT]
> **Statistical Honesty & Authority Invariant:**
> The Python ML service produces an **unsupervised geometric anomaly score**, strictly indicating deviation from baseline normal traffic. It does **not** assert empirical fraud/chargeback probability. Authoritative decisioning remains 100% governed by the Java rule ensemble. ML failures never fabricate a zero-risk prediction and never block live payments.

---

## 📡 Native 9-Feature Inference Contract

Communication conforms to **Contract v1.0.0** and **Schema v2.0.0**:

| Index | Feature | Type | Range / Encoding | Description |
| :---: | :--- | :---: | :---: | :--- |
| `0` | `amount` | `float32` | $[0.01, 1000000.0]$ | Transaction monetary amount |
| `1` | `amount_zscore` | `float32` | $[-5.0, 50.0]$ | Spending z-score against cardholder baseline |
| `2` | `tx_velocity_60s` | `float32` | $[1.0, 1000.0]$ | Rolling 60-second transaction count |
| `3` | `is_vpn_tor` | `float32` | $\{0.0, 1.0\}$ | Binary flag for Tor exit node / VPN proxy |
| `4` | `device_trust_match` | `float32` | $\{-1.0, 0.0, 1.0\}$ | $1.0 = \text{Trusted}, 0.0 = \text{New}, -1.0 = \text{Unseasoned}$ |
| `5` | `impossible_travel_flag` | `float32` | $\{0.0, 1.0\}$ | Binary flag for transit velocity violation |
| `6` | `card_network_code` | `float32` | $\{0.0, 1.0, 2.0, 3.0, 4.0\}$ | $1=\text{Visa}, 2=\text{Mastercard}, 3=\text{Amex}, 4=\text{Discover}$ |
| `7` | `utc_hour_of_day` | `float32` | $[0.0, 23.0]$ | UTC hour of transaction |
| `8` | `utc_day_of_week` | `float32` | $[1.0, 7.0]$ | UTC day of week ($1=\text{Monday}, 7=\text{Sunday}$) |

---

## 🔬 Supervised Research Benchmark (IEEE-CIS)

The ML repository also contains the offline **IEEE-CIS 590K transaction supervised benchmark**:
- **Algorithms**: LightGBM, XGBoost GPU, Logistic Regression.
- **Features**: 433 engineered features with frequency encoding and null indicator modeling.
- **Performance**: Test ROC-AUC $> 0.90$, PR-AUC $> 0.65$.
- **Separation**: Kept strictly as an offline research benchmark and partner pilot reference. Not used in native 9-feature live inference to preserve statistical integrity.

---

## 🖥️ System Workspaces & Navigation

### 1. Multi-Role Authentication Gateway (`LoginDialog`)
- **Responsive Layout**: Modern dark charcoal aesthetic (`#0C0E14`) with robotic hands visual assets.
- **Dual Password Support**: Accepts `admin123` or `12345` for lead investigator login.
- **Role Routing**:
  - **Administrator Console**: Enter `admin` to access full security controls, model analytics, and audit logs.
  - **Cardholder Client Dashboard**: Enter username to access card selection and dedicated account transaction portal.

### 2. Admin Security Dashboard (`FraudDetectionDashboard`)
- **System Overview**: 5 Live KPI summary cards:
  1. *Total Screened Transactions*
  2. *Blocked Malicious Threats*
  3. *Step-Up Challenges Triggered*
  4. *System Fraud Rate*
  5. **`ML ADVISORY STATUS: ONLINE / OFFLINE`** (Real-time monitoring of port 8000)
- **All Transactions**: Filterable, sortable audit table with real-time status search, risk tier filtering, and one-click forensic drill-down.
- **Forensic Investigation Dialog (`ForensicDetailDialog`)**:
  - Complete cardholder audit trail and masked PAN (`•••• 4242`).
  - Authoritative rule detector breakdown and point assignments.
  - Dedicated **Sentinel ML Advisory Card**: Active Model, Version, Advisory Score, Outlier Classification, Latency, and Status.
- **Model Analytics**: Registered sub-detectors, weights (0.85–1.00), latency distributions, and SHAP feature attribution waterfalls.

---

## 🗄️ Database & Security Architecture

The platform operates an embedded SQLite database (`sentinel_fraud.db`) using JDBC connection pooling and parameterized SQL queries:
- **`transactions`**: Complete transaction journal storing transaction ID, customer, amount, payment method, merchant, location, IP address, timestamp, risk score, verdict, and analyst status.
- **`user_profiles`**: Baseline behavioral profiles including historical average spending ($\mu$), standard deviation ($\sigma$), transaction count, chargeback history, trusted device hash, and blacklist status.
- **`system_configurations`**: Persisted operational parameters including risk thresholds, velocity caps, and proxy security policies.
- **`audit_logs`**: Immutable, append-only security log recording analyst actions.

---

## 🚀 Quickstart & One-Click Execution

### Prerequisites
- **Java Development Kit (JDK)**: OpenJDK 17 or higher.
- **Python**: Python 3.11 / 3.12 (optional for ML Advisory; Java runs in fail-safe mode if Python is absent).

### 1-Click Launch (Recommended)
Double-click:
```cmd
launch-demo.bat
```
This script dynamically locates Java 17+, discovers `sentinel-ml`, launches the background Python microservice on `127.0.0.1:8000`, waits for `/health` confirmation, verifies/builds `SentinelFraudDefense.jar`, and opens the GUI.

### Clean Shutdown
Double-click:
```cmd
stop-demo.bat
```
Terminates any background SENTINEL ML microservice processes on port 8000 safely without terminating unrelated processes.

---

## 🧪 Verification & Regression Testing

Execute test suites directly from the terminal:

### Java Test Suite (32 Tests)
```powershell
# Compile fat JAR
.\build-jar.bat

# Run contract, shadow-mode, backend, analytics, and E2E tests
java -cp "bin;lib/*" com.sentinel.test.NativeMLInferenceContractTest
java -cp "bin;lib/*" com.sentinel.test.ShadowModeInfrastructureTest
java -cp "bin;lib/*" com.sentinel.test.HttpNativeMLBackendTest
java -cp "bin;lib/*" com.sentinel.test.EndToEndMLIntegrationTest
java -cp "bin;lib/*" com.sentinel.test.ModelAnalyticsTest
java -cp "bin;lib/*" com.sentinel.test.LivePythonServiceIntegrationTest
```
**Expected Outcome**: All tests PASS (100%).

### Python Test Suite (188 Tests)
```powershell
cd ../sentinel-ml
.venv\Scripts\python.exe -m unittest discover -s tests -v
```
**Expected Outcome**: 188 / 188 PASS (100%).
