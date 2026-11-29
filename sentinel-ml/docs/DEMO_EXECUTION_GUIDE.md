# SENTINEL AI — Comprehensive Demonstration & Execution Guide
**Project:** SENTINEL AI Fraud Defense System  
**Document Version:** 1.0.0  
**Target Audience:** Academic Examiners, Evaluators, System Administrators, Defense Committee  
**Workspaces:**  
- Java GUI Application: `ai-fraud-detection-java`  
- Python ML Microservice: `sentinel-ml`  

---

## 1. Executive Summary & Demonstration Objectives

SENTINEL AI is a hybrid fraud defense platform combining:
1. An **Authoritative Multi-Detector Rule Ensemble** in Java (`CompositeEnsembleDetector`), delivering sub-millisecond, deterministic, explainable enforcement decisions (`APPROVED`, `CHALLENGE_3DS`, `AUTO_BLOCKED`).
2. An **Asynchronous ML Advisory Microservice** in Python (`sentinel-ml`), providing unsupervised multi-attribute anomaly scoring (`RobustStatisticalAnomalyDetector`, `IsolationForestAnomalyDetector`) and explainability (SHAP feature attribution) via strict HTTP contract (`v1/predict` on `127.0.0.1:8000`).

This execution guide provides a turnkey walkthrough for running and presenting SENTINEL AI on any Windows workstation without configuration surprises.

---

## 2. Environment Prerequisites

### 2.1 Software Requirements
| Dependency | Required Version | Verification Command | Purpose |
| :--- | :--- | :--- | :--- |
| **Operating System** | Windows 10/11 (x64) | `winver` | Native desktop host environment |
| **Java JDK / JRE** | OpenJDK 17 or higher | `java -version` | Java Swing GUI & Decision Engine |
| **Python** | Python 3.11 / 3.12 | `python --version` | Anomaly inference microservice |
| **Database** | SQLite 3 (Bundled) | Auto-loaded via JDBC | Read-only ledger (`sentinel_fraud.db`) |

### 2.2 Repository Directory Layout
To run without path modifications, both repositories should reside in adjacent directories:
```text
C:\Users\<USER>\...
├── ai-fraud-detection-java/
│   ├── launch-demo.bat              <- 1-Click Master Launcher
│   ├── stop-demo.bat                <- 1-Click Clean Shutdown
│   ├── build-jar.bat                <- Build Fat JAR + Run Tests
│   ├── SentinelFraudDefense.jar     <- Pre-packaged Executable Fat JAR
│   ├── sentinel_fraud.db            <- Audited SQLite Database (2,352 txs)
│   └── src/                         <- Java Source Code
└── sentinel-ml/
    ├── .venv/                       <- Python Virtual Environment
    ├── artifacts/                   <- Pre-trained Model Artifacts
    │   ├── robust_statistical_detector.json
    │   └── isolation_forest_detector.joblib
    ├── src/inference/server.py      <- Standard-Library HTTP Microservice
    └── tests/                       <- 188 Unit & Security Tests
```

---

## 3. One-Click Demonstration Startup

### Step 1: Run Master Launcher
Open File Explorer, navigate to `ai-fraud-detection-java`, and double-click:
```cmd
launch-demo.bat
```
*(Or run `launch-demo.bat` in Command Prompt / PowerShell).*

### What `launch-demo.bat` Does Automatically:
1. **Validates Java 17+ Environment**: Checks `%JAVA_HOME%` and system PATH.
2. **Validates Python Environment**: Discovers `sentinel-ml\.venv\Scripts\python.exe`.
3. **Spawns Python ML Service**: Starts `src/inference/server.py --port 8000` in a minimized background window.
4. **Performs Health Check Polling**: Polls `http://127.0.0.1:8000/health` until HTTP 200 `{"status":"UP"}` is confirmed.
5. **Verifies/Builds Fat JAR**: Checks for `SentinelFraudDefense.jar` (builds it automatically if missing).
6. **Launches Java Desktop Application**: Displays the modern high-DPI Dark Mode GUI.

---

## 4. Authentication Credentials

Upon startup, the SENTINEL AI Authentication dialog appears:

| Field | Accepted Values | Role & Privileges |
| :--- | :--- | :--- |
| **Username** | `admin` | System Administrator / Lead Fraud Investigator |
| **Password** | `admin123` or `12345` | Full access to Overview, Model Analytics, and Live Logs |
| **Evaluator Login** | *Any operator name* | Standard investigator mode |

> **Note**: Dual password support (`admin123` / `12345`) is baked in to ensure evaluators never encounter login lockouts during live presentations.

---

## 5. Live Defense Demonstration Script (15-Minute Flow)

### Act I: Health & System Integrity Verification (2 Minutes)
1. **Observe the Header KPI Cards**:
   - Point out the 5 KPI metric cards across the top of the dashboard:
     * Card 1: *Total Transactions* (2,352 audited historical records)
     * Card 2: *Blocked Threats* (High-confidence malicious events)
     * Card 3: *Challenges Triggered* (Step-up 3DS authentications)
     * Card 4: *System Fraud Rate*
     * Card 5: **`ML ADVISORY STATUS: ONLINE`** with low-latency badge.
2. **Point out the Architecture Separation**:
   - Explain to the committee: *“The 5th KPI card monitors the decoupled Python ML inference service on localhost:8000. If the Python service goes down, the core rule engine continues uninterrupted.”*

---

### Act II: Real-Time Transaction Ingestion & Rule Decisioning (3 Minutes)
1. **Examine the Live Transaction Table**:
   - Point out columns: `Transaction ID`, `Timestamp`, `User / Cardholder`, `Amount`, `IP Location`, `Risk Score`, `Rule Verdict`, and `ML Advisory`.
2. **Review Decision Tiers**:
   - **`APPROVED` (Green)**: Score 0–54. Clean customer spending patterns.
   - **`CHALLENGE_3DS` (Amber)**: Score 55–79. Elevated velocity or minor geo-mismatch.
   - **`AUTO_BLOCKED` (Red)**: Score 80–100. Severe anomaly (Tor exit node, blacklisted canvas fingerprint, extreme monetary spike).
3. **Reiterate Decision Authority**:
   - Note that the `Rule Verdict` is computed deterministically in Java in $<1.5\text{ ms}$, enforcing regulatory compliance and zero opaque false blocks.

---

### Act III: Deep-Dive Forensic Investigation Dialog (4 Minutes)
1. **Select an Anomalous Transaction**:
   - In the transaction table, find a high-risk or blocked transaction (e.g., amount > $1,000 or Tor IP address) and double-click the row (or click *Investigate*).
2. **Inspect the Forensic Investigation Dialog**:
   - A modal dark-theme dialog appears showing comprehensive audit data:
     * **Cardholder & Payment Details**: Masked PAN (`•••• 4242`), IP Geolocation, Device Fingerprint.
     * **Authoritative Ensemble Decision**: Exact breakdown from `VelocityAnomalyDetector`, `GeoLocationAnomalyDetector`, `DeviceFingerprintDetector`, and `AmountSpikeDetector`.
     * **Dedicated ML Advisory Card**:
       - *Microservice State*: `ONLINE (127.0.0.1:8000)`
       - *Model ID*: `robust-statistical-detector` (v1.0.0)
       - *Advisory Anomaly Score*: Normalized score (e.g., `0.9421`)
       - *Classification*: `[HIGH ANOMALY]` (Red badge)
       - *Inference Latency*: `< 2.0 ms`
     * **Explainability Attributions**:
       - Displaying multi-attribute contributions (e.g., `Amount MAD: +45 pts`, `Tor/Proxy: +35 pts`).
3. **Statistical Honesty Check**:
   - Clarify for the committee: *“SENTINEL AI strictly distinguishes anomaly scores from fraud probabilities. An anomaly score of 0.94 denotes that the transaction is in the top 1% multi-attribute tail relative to baseline behavior; it is not an unverified probability of a chargeback.”*

---

### Act IV: Model Analytics & Ensemble Architecture (3 Minutes)
1. **Navigate to the "Model Analytics" Tab**:
   - Click the **Model Analytics** tab in the dashboard navigation bar.
2. **Review Registered Sub-Detectors**:
   - The UI displays the 5 registered engines:
     1. *Velocity Burst Monitor* (Weight: 0.95)
     2. *Geo-Velocity & Proxy Sentry* (Weight: 1.00)
     3. *Device Integrity Sentinel* (Weight: 0.90)
     4. *Monetary Value Outlier Detector* (Weight: 0.85)
     5. *Python ML Advisory Microservice* (Asynchronous Informational Tier)
3. **Review Performance & Attributions**:
   - Display evaluation latency charts ($<2\text{ ms}$ processing time) and attribution waterfalls.

---

### Act V: Live Resilience & Fail-Safe Demonstration (3 Minutes)
*This is the most impressive part of the defense, demonstrating enterprise-grade error containment.*

1. **Simulate an ML Microservice Crash**:
   - Open Command Prompt and run:
     ```cmd
     stop-demo.bat
     ```
   - *Result*: The Python process on port 8000 is terminated immediately.
2. **Observe Java Dashboard Response**:
   - The Java application **does not crash, freeze, or drop frames**.
   - The 5th KPI card updates to: **`ML ADVISORY STATUS: OFFLINE`** (Amber/Red indicator).
3. **Process / Inspect a New Transaction**:
   - Double-click any transaction in the table.
   - The transaction decision remains **100% functional and authoritative**.
   - In the Forensic Dialog, the ML card displays:
     * *Status*: `OFFLINE (Fail-Safe Mode Active)`
     * *Message*: `Rule-based decisions continue unimpeded.`
4. **Demonstrate Automatic Recovery**:
   - Restart the Python service:
     ```cmd
     cd C:\Users\PLAY\.gemini\antigravity\scratch\sentinel-ml
     .venv\Scripts\python.exe src\inference\server.py --port 8000
     ```
   - Within seconds, the Java background poller detects port 8000 is healthy.
   - The KPI card switches back to **`ML ADVISORY STATUS: ONLINE`**.
   - No application restart is required!

---

## 6. Clean Shutdown Procedure

When the demonstration is complete:
1. Close the Java GUI window.
2. Double-click `stop-demo.bat` to terminate any background Python microservices on port 8000.
3. Verify via PowerShell that no lingering processes remain:
   ```powershell
   Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue
   ```

---

## 7. Verification Test Suites

Both test suites can be executed independently to demonstrate system rigor to examiners:

### 7.1 Java Test Suite (32 Tests)
Run from `ai-fraud-detection-java`:
```cmd
java -cp "bin;lib\*" com.sentinel.test.NativeMLInferenceContractTest
java -cp "bin;lib\*" com.sentinel.test.ShadowModeInfrastructureTest
java -cp "bin;lib\*" com.sentinel.test.HttpNativeMLBackendTest
java -cp "bin;lib\*" com.sentinel.test.ModelAnalyticsTest
java -cp "bin;lib\*" com.sentinel.test.EndToEndMLIntegrationTest
```
**Expected Outcome**: 32 / 32 Passed (100%).

### 7.2 Python Test Suite (188 Tests)
Run from `sentinel-ml`:
```cmd
.venv\Scripts\python.exe -m unittest discover -s tests -p test_*.py
```
**Expected Outcome**: 188 / 188 Passed (100%).

---

## 8. Troubleshooting & FAQ

| Symptom | Cause | Solution |
| :--- | :--- | :--- |
| **Port 8000 in use** | A previous Python service was not shut down | Run `stop-demo.bat` to release port 8000 |
| **Java runtime missing** | `java` not on PATH | Set `JAVA_HOME` to JDK 17+ directory |
| **ML card shows OFFLINE** | Python server not running | Launch via `launch-demo.bat` or run `server.py` manually |
| **Database locked** | SQLite locked by another process | Close any DB browser tools accessing `sentinel_fraud.db` |
