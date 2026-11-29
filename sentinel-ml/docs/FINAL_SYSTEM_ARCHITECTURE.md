# SENTINEL AI — Final System Architecture Specification
**Document Version:** 1.0.0  
**Status:** Approved for Academic Submission  
**Author:** SENTINEL AI Engineering & ML Core Team  
**Workspaces:**  
- `ai-fraud-detection-java` (Authoritative Decision Engine & Presentation Layer)  
- `sentinel-ml` (Unsupervised ML Anomaly Detection & Feature Intelligence Engine)  

---

## 1. Architectural Philosophy & Dual-Pillar Design

SENTINEL AI addresses the fundamental trade-off in modern financial risk management: **the conflict between algorithmic accuracy and operational determinism**.

Modern supervised deep learning and gradient boosted decision trees provide exceptional pattern discovery over high-dimensional transaction spaces. However, deploying monolithic ML models directly in the blocking path of payment gateways introduces critical operational vulnerabilities:
- **Unpredictable Latency & Tail Spikes**: Garbage collection, matrix operations, or external network requests can delay gateway response times beyond 100ms authorization SLAs.
- **Opacity & Compliance Failure**: Opaque black-box models cannot furnish immediate, legally binding justification for transaction blocking under adverse action notice regulations (e.g., FCRA, GDPR Article 22).
- **Catastrophic Failure Modes**: A crash or drift in an external model service can halt payment processing completely or trigger mass false-positive block avalanches.

To solve this, SENTINEL AI implements a **Dual-Pillar Architecture**:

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

---

## 2. High-Level Component Topology

```mermaid
flowchart TD
    subgraph ClientLayer ["Client & Ingestion Layer"]
        TX[Incoming Payment Transaction]
        CSV[Authorized Ledger Ingestion CSV]
    end

    subgraph JavaRuntime ["Java Enterprise Core (ai-fraud-detection-java)"]
        FDE[FraudDetectionEngine]
        CDE[CompositeEnsembleDetector]
        
        subgraph RuleDetectors ["Authoritative Sub-Detectors"]
            VAD[VelocityBurstMonitor<br/>Weight: 0.95]
            GLAD[GeoVelocityProxySentry<br/>Weight: 1.00]
            DFD[DeviceIntegritySentinel<br/>Weight: 0.90]
            ASD[MonetarySpikeDetector<br/>Weight: 0.85]
        end
        
        DB[(SQLite Audit Store<br/>sentinel_fraud.db)]
        ADAPT[NativeMLInferenceAdapter]
        HTTP_CLIENT[HttpNativeMLBackend<br/>java.net.http.HttpClient]
        DASH[FraudDetectionDashboard<br/>Swing High-DPI Dark UI]
        DETAIL[ForensicDetailDialog<br/>Audit & Attributions]
    end

    subgraph PythonMicroservice ["Python ML Microservice (sentinel-ml)"]
        SRV[InferenceServer<br/>http.server on 127.0.0.1:8000]
        ROUTER[Route Dispatcher<br/>GET /health | POST /v1/predict]
        VALID[ContractValidator<br/>Schema v2.0.0 & Contract v1.0.0]
        
        subgraph AnomalyEngines ["Native Anomaly Detectors"]
            ROBUST[RobustStatisticalAnomalyDetector<br/>MAD Distance + Discrete Penalties]
            IFOREST[IsolationForestAnomalyDetector<br/>200-Tree Inverted Path Depth]
        end
        
        SHAP_ENG[SHAP & Attribution Generator]
    end

    TX --> FDE
    CSV --> FDE
    FDE --> CDE
    CDE --> VAD & GLAD & DFD & ASD
    CDE --> DB
    CDE --> DASH
    
    FDE -.->|Async Feature Vector| ADAPT
    ADAPT --> HTTP_CLIENT
    HTTP_CLIENT -->|HTTP POST 50ms Timeout| SRV
    SRV --> ROUTER --> VALID
    VALID --> ROBUST & IFOREST
    ROBUST & IFOREST --> SHAP_ENG
    SHAP_ENG -->|JSON Response| HTTP_CLIENT
    HTTP_CLIENT -.->|Advisory Payload| ADAPT
    ADAPT -.->|Enrich Forensic View| DETAIL
    DASH --> DETAIL
```

---

## 3. Pillar 1: Authoritative Decision Ensemble (Java)

The core decisioning engine runs inside the Java JVM, completely isolated from external process crashes or network latencies.

### 3.1 Sub-Detector Composition & Weighting
The `CompositeEnsembleDetector` aggregates four specialized deterministic detectors via a normalized weighted linear combination:

$$\text{Composite Risk Score} = \sum_{i=1}^{4} w_i \cdot \text{Score}_i$$

Where weights are calibrated to reflect empirical fraud risk contribution:
1. **Geo-Velocity & Proxy Sentry (`GeoLocationAnomalyDetector`)**: Weight $w = 1.00$. Evaluates impossibility of travel (super-sonic flight speed $> 900\text{ km/h}$) and high-risk network topologies (Tor exit nodes, residential proxies, known data center IP ranges).
2. **Velocity Burst Monitor (`VelocityAnomalyDetector`)**: Weight $w = 0.95$. Analyzes transaction frequency bursts within 1-minute and 1-hour rolling sliding windows per cardholder and account.
3. **Device Integrity Sentinel (`DeviceFingerprintDetector`)**: Weight $w = 0.90$. Computes device trust scores based on canvas fingerprint entropy, user-agent anomalies, hardware concurrency shifts, and device blacklist hits.
4. **Monetary Value Outlier Detector (`AmountSpikeDetector`)**: Weight $w = 0.85$. Computes the transaction amount deviation relative to the customer’s rolling baseline historical mean and standard deviation.

### 3.2 Decision Boundary Matrix
The aggregated score $\text{Score}_{\text{composite}} \in [0, 100]$ triggers deterministic, fully compliant operational verdicts:
- **`APPROVED` ($0 \le \text{Score} < 55$)**: Transaction executes with zero friction.
- **`CHALLENGE_3DS` ($55 \le \text{Score} < 80$)**: Transaction requires step-up authentication (SMS OTP, biometric prompt, or 3-D Secure challenge).
- **`AUTO_BLOCKED` ($80 \le \text{Score} \le 100$)**: Immediate authorization rejection. Transaction is flagged in the audit log with explicit attribution codes.

---

## 4. Pillar 2: Native ML Advisory Microservice (Python)

The Python ML pipeline operates strictly as an **informational advisory tier**. It runs on `127.0.0.1:8000` using standard-library `http.server`, eliminating heavyweight external runtime dependencies.

### 4.1 Strict Contract Specifications
All inter-process communication conforms to **Contract v1.0.0** and **Schema v2.0.0**.

#### 8-Dimensional Native Feature Vector (Schema v2.0.0)
| Index | Feature Name | Type | Description |
| :---: | :--- | :---: | :--- |
| `0` | `amount` | `float32` | Transaction amount in primary currency (USD equivalent) |
| `1` | `hour_of_day` | `float32` | Local transaction hour $[0.0, 23.0]$ |
| `2` | `day_of_week` | `float32` | Day of week $[0.0, 6.0]$ |
| `3` | `velocity_1h` | `float32` | Rolling transaction count in the preceding 60 minutes |
| `4` | `geo_distance_km`| `float32` | Great-circle distance from cardholder baseline location |
| `5` | `device_trust_score` | `float32` | Hardware & device reputation coefficient $[0.0, 1.0]$ |
| `6` | `is_vpn_proxy` | `float32` | Binary flag ($1.0 = \text{VPN/Tor/Proxy}, 0.0 = \text{Direct}$) |
| `7` | `failed_attempts_24h`| `float32` | Consecutive failed authentication attempts in last 24h |

#### API Endpoints
- **`GET /health`**:
  ```json
  {
    "status": "UP",
    "service": "sentinel-ml-inference",
    "active_model_id": "robust-statistical-detector",
    "active_model_version": "1.0.0"
  }
  ```
- **`POST /v1/predict`**:
  - Request body:
    ```json
    {
      "contract_version": "1.0.0",
      "request_id": "4b97d130-97cc-4299-9ea2-2cb53531bfa9",
      "transaction_id": "TX-10948",
      "timestamp_ms": 1791726776980,
      "feature_schema_version": "2.0.0",
      "features": [450.00, 14.0, 3.0, 2.0, 42.5, 0.95, 0.0, 0.0]
    }
    ```
  - Response body:
    ```json
    {
      "contract_version": "1.0.0",
      "request_id": "4b97d130-97cc-4299-9ea2-2cb53531bfa9",
      "model_id": "robust-statistical-detector",
      "model_version": "1.0.0",
      "status": "SUCCESS",
      "fraud_risk_score": 0.1842,
      "calibrated_probability": 0.1842,
      "error_code": null,
      "error_message": null,
      "latency_ms": 0.18
    }
    ```

---

## 5. Mathematical Formulations of Anomaly Scoring

SENTINEL AI deploys two mathematically rigorous unsupervised anomaly detectors.

### 5.1 Robust Statistical Anomaly Detector
The `RobustStatisticalAnomalyDetector` is non-parametric and resistant to extreme historical outliers. It uses the **Median Absolute Deviation (MAD)** rather than standard deviation:

$$\text{MAD}_j = \text{median}\left(\left| x_{i, j} - \text{median}(X_j) \right|\right)$$

For any incoming transaction feature vector $x$:
1. Continuous attributes (amount, distance, velocity) are standardized into robust z-scores:
   $$z_j = \frac{\left| x_j - \text{median}(X_j) \right|}{1.4826 \cdot \text{MAD}_j}$$
2. Discrete risk flags (VPN proxy, failed attempts) contribute additive non-linear penalties:
   $$\text{Penalty}_{\text{discrete}} = \beta_1 \cdot \mathbb{I}_{(\text{is\_vpn} = 1)} + \beta_2 \cdot (\text{failed\_attempts})$$
3. Aggregated Raw Score:
   $$S_{\text{raw}} = \sum_{j} w_j z_j + \text{Penalty}_{\text{discrete}}$$
4. **Sigmoid Normalization Centered at 99th Percentile Threshold**:
   The raw score is mapped into the unit interval $[0.0, 1.0]$ via a logistic sigmoid centered at the calibrated 99th percentile threshold $\tau = 7.5248$ with scale parameter $s = 2.0$:
   $$z = \frac{S_{\text{raw}} - \tau}{s} = \frac{S_{\text{raw}} - 7.5248}{2.0}$$
   $$\text{advisory\_score} = \frac{1}{1 + e^{-z}}$$

### 5.2 Isolation Forest Anomaly Detector
The `IsolationForestAnomalyDetector` employs an ensemble of 200 isolation trees ($t = 200$). It measures how few recursive orthogonal partitions are required to isolate a point:
1. Average path length $E(h(x))$ across all trees is compared against the average path length of an unsuccessful search in a Binary Search Tree (BST) of size $n$:
   $$c(n) = 2 \ln(n - 1) + 0.5772156649\text{ (Euler-Mascheroni)} - \frac{2(n - 1)}{n}$$
2. Standard isolation score:
   $$S_{\text{if}}(x) = 2^{-\frac{E(h(x))}{c(n)}}$$
3. **Sigmoid Normalization Centered at 99th Percentile Threshold**:
   Calibrated at threshold $\tau_{\text{if}} = 0.5614$ with scale $s = 0.05$:
   $$z = \frac{S_{\text{if}} - \tau_{\text{if}}}{s} = \frac{S_{\text{if}} - 0.5614}{0.05}$$
   $$\text{advisory\_score} = \frac{1}{1 + e^{-z}}$$

### 5.3 Classification Tiers & Statistical Interpretation
| Advisory Score Range | Classification | Statistical Meaning | Forensic Visual Badge |
| :---: | :---: | :--- | :---: |
| $[0.00, 0.40)$ | **`NORMAL`** | Conforms to $\le 90\text{th}$ percentile clean baseline | Green |
| $[0.40, 0.70)$ | **`ELEVATED`** | Deviates into $90\text{th}-98\text{th}$ percentile tail | Amber |
| $[0.70, 1.00]$ | **`HIGH ANOMALY`** | Extreme outlier ($> 99\text{th}$ percentile anomaly) | Red |

> **CRITICAL SCIENTIFIC INVARIANT**:  
> In compliance with strict academic integrity, SENTINEL AI **never** labels anomaly scores as empirical fraud probabilities. An anomaly score of $0.94$ indicates a severe multi-attribute geometric outlier, not a 94% probability of a financial chargeback.

---

## 6. End-to-End Execution Sequence Diagrams

### 6.1 Online Ingestion & Advisory Flow
```mermaid
sequenceDiagram
    autonumber
    actor Customer as Payment Gateway / User
    participant FDE as FraudDetectionEngine (Java)
    participant CED as CompositeEnsembleDetector
    participant ADAPT as NativeMLInferenceAdapter
    participant HTTP as HttpNativeMLBackend
    participant PY as Python Microservice (127.0.0.1:8000)
    participant DB as SQLite (sentinel_fraud.db)

    Customer->>FDE: submitTransaction(tx)
    FDE->>CED: analyze(tx, history)
    Note over CED: Sub-millisecond Rule Evaluation (<1.5ms)
    CED-->>FDE: DetectionResult (APPROVED / CHALLENGE / BLOCKED)
    
    par Asynchronous ML Advisory Query
        FDE->>ADAPT: evaluateAdvisory(tx)
        ADAPT->>HTTP: predict(NativeInferenceRequest)
        HTTP->>PY: HTTP POST /v1/predict (50ms timeout)
        Note over PY: Schema Validation & Sigmoid MAD Inference (<0.2ms)
        PY-->>HTTP: HTTP 200 JSON Response
        HTTP-->>ADAPT: NativeInferenceResponse (SUCCESS, score=0.18)
        ADAPT-->>FDE: attachMlResponse(tx)
    and Audit Ledger Persistence
        FDE->>DB: INSERT INTO transactions (tx, result)
    end

    FDE-->>Customer: Authoritative Rule Verdict (Immediately)
```

### 6.2 Fail-Safe Service Disruption Flow
```mermaid
sequenceDiagram
    autonumber
    participant FDE as FraudDetectionEngine (Java)
    participant HTTP as HttpNativeMLBackend
    participant PY as Python Microservice (Crashed/Stopped)
    participant UI as Dashboard & Forensic Dialog

    FDE->>HTTP: predict(NativeInferenceRequest)
    HTTP->>PY: HTTP POST /v1/predict
    Note over HTTP,PY: Connection Refused / Socket Timeout (50ms)
    HTTP-->>FDE: Fallback: InferenceResponse(MODEL_UNAVAILABLE, score=null)
    Note over FDE: Fail-Silent Error Containment Activated
    FDE->>UI: Update KPI: [ML ADVISORY: OFFLINE]
    Note over UI: Core Rule Decisions Remain 100% Unhindered
```

---

## 7. Security, Privacy & Compliance Architecture

### 7.1 Data Protection Safeguards
- **Zero Raw PAN Storage**: Primary Account Numbers are never accepted, stored, or processed in cleartext. All account identifiers are cryptographically hashed or masked to the last 4 digits (`Visa •• 4242`).
- **Zero Credential Logging**: Passwords, CVV security codes, and full billing addresses are excluded from log statements, database rows, and inference JSON payloads.
- **Hardware Hash Anonymization**: Device canvases and user-agent strings are hashed via SHA-256 before feature extraction.
- **Local-Only Microservice Binding**: The Python microservice binds exclusively to loopback address `127.0.0.1`. It refuses all non-local connections, preventing unauthorized cross-network inference calls.

### 7.2 Fault Containment & Bounded Execution
- **HTTP Client Timeouts**: `HttpNativeMLBackend` enforces an aggressive 50ms read/connect timeout. Even if Python hangs indefinitely, the Java thread unblocks immediately.
- **Dedicated Daemon Thread Pool**: ML calls execute on a decoupled daemon executor service, guaranteeing that GUI event dispatching (EDT) and payment processing threads never suffer from thread starvation or UI freezes.
- **Read-Only Database Integrity**: Ingestion, validation, and demo scripts operate on strictly isolated staging databases or read-only connection profiles, preserving the authoritative 2,352-transaction baseline in `sentinel_fraud.db`.
