# SENTINEL AI ML — Shadow-Mode Execution & Observability Design

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 13 (Shadow-Mode Infrastructure & Controlled Rollout Preparation)  
**Status**: APPROVED ARCHITECTURAL SPECIFICATION (Inactive by Default)  
**Target Systems**: `ai-fraud-detection-java` & `sentinel-ml`  

---

## 1. Objective & Scope

This document specifies the isolated shadow-execution coordinator, structured telemetry, privacy controls, and offline comparison methodology for SENTINEL AI.

The purpose of shadow mode is to evaluate future native machine learning models in a non-disruptive, dual-scoring capacity alongside existing heuristic rule detectors.

### Strict Non-Negotiable Boundaries:
1. **Disabled by Default**: Both `NativeMLInferenceAdapter` and `ShadowExecutionCoordinator` default to `enabled = false`.
2. **Zero Live Pipeline Mutation**: Shadow execution is completely decoupled from `CompositeEnsembleDetector` and `FraudDetectionEngine`. Live decisions (`APPROVED`, `CHALLENGE_3DS`, `AUTO_BLOCKED`), customer alerts, and analyst queues remain 100% immune.
3. **Emergency Kill Switch**: A global kill switch (`triggerEmergencyStop()`) immediately terminates all shadow evaluation threads and drops incoming shadow events.
4. **Zero Dependency Overhead**: No external C++ libraries or ONNX Runtime native DLLs are added until verified data gates are met.
5. **No Score Fabrication**: If a model is missing, unapproved, or times out, an explicit `MODEL_UNAVAILABLE` or `TIMEOUT` status is recorded with a strictly `null` score. A failure is never silently masked as a clean zero.

---

## 2. Architecture & Execution Isolation

```mermaid
sequenceDiagram
    autonumber
    participant Engine as FraudDetectionEngine (Live Thread)
    participant Rules as CompositeEnsembleDetector
    participant Storage as SQLite DAO
    participant Coord as ShadowExecutionCoordinator
    participant Adapter as NativeMLInferenceAdapter
    participant Backend as NativeMLBackend (Future / Mock)

    Engine->>Rules: analyze(tx, profile)
    Rules-->>Engine: liveResult (Verdict, Score, Threat)
    Engine->>Storage: save(tx, liveResult)
    
    rect rgb(240, 248, 255)
        Note over Engine,Coord: Asynchronous Non-Blocking Handoff
        Engine-->>Coord: submitShadowEvaluationAsync(tx, profile, velocity, liveResult)
    end
    
    Note over Coord: 1. Kill Switch Active? (If true -> Abort)<br/>2. Shadow Mode Enabled? (If false -> Skip)<br/>3. Extract 9 Native Features
    
    alt Inactive or Kill Switch
        Coord->>Coord: recordDisabledOrSkipped()
    else Active Shadow Trial
        Coord->>Adapter: predict(NativeInferenceRequest)
        Adapter->>Backend: execute(request) [Max 50ms Timeout]
        Backend-->>Adapter: NativeInferenceResponse
        Adapter-->>Coord: Validated Response
        Note over Coord: 4. Build Privacy-Safe ShadowInferenceEvent<br/>5. Append to Bounded Buffer (Max 1000)
    end
    Note over Engine: Live transaction response returned to customer with zero delay
```

### Safety Mechanics:
- **Asynchronous Execution**: Live processing threads submit shadow evaluations via `submitShadowEvaluationAsync()` to a dedicated daemon thread pool.
- **Exception Containment**: The coordinator encloses all operations in a top-level `try ... catch (Throwable t)` block. Any runtime failure (e.g. out-of-memory, thread interruption, backend crash) is logged, counted in metrics, and swallowed without affecting live transactions.
- **Bounded Buffer**: In-memory event history is strictly capped at `MAX_EVENT_BUFFER_SIZE = 1000` via a circular ring buffer. Eviction ensures zero memory leakage during high-throughput traffic.

---

## 3. Privacy-Preserving Event Schema

Shadow events capture only the minimum telemetry required to reconcile model predictions against live decisions and post-settlement verified labels.

### Schema Fields (`ShadowInferenceEvent`):
| Field | Type | Example | Description |
|---|---|---|---|
| `event_id` | `UUID string` | `"3c9b1f2e-..."` | Unique identifier for the shadow evaluation. |
| `timestamp_ms` | `long` | `1792050734000` | UTC epoch timestamp of the shadow execution. |
| `contract_version` | `string` | `"1.0.0"` | Inference contract version. |
| `schema_version` | `string` | `"2.0.0"` | Feature schema version (`sentinel_native_features`). |
| `transaction_id` | `string` | `"TX-99402"` | Stable business key used for future label joining. |
| `model_id` | `string` | `"sentinel-native-gbdt"` | Model artifact identifier (`"none"` if uninitialized). |
| `model_version` | `string` | `"1.0.0"` | Model artifact semantic version. |
| `inference_status` | `enum` | `SUCCESS` | Execution outcome status. |
| `fraud_risk_score` | `float32 / null` | `0.425` | Model score in $[0.0, 1.0]$. **Strictly null** if status $\neq$ `SUCCESS`. |
| `calibrated_prob` | `float32 / null` | `null` | Isotonically calibrated probability, if available. |
| `latency_ms` | `float64` | `1.15` | Total execution duration in milliseconds. |
| `failure_category` | `string / null` | `null` | Standardized error code (e.g. `ERR_MODEL_UNAVAILABLE`). |
| `failure_message` | `string / null` | `null` | Sanitized diagnostic error string. |
| `live_verdict` | `string` | `"APPROVED"` | Decision issued by existing rule ensemble. |
| `live_risk_score` | `integer` | `15` | Heuristic risk score calculated by live engine. |
| `live_threat` | `string` | `"Normal Cadence"` | Dominant threat tag identified by rule engine. |

### Strict Privacy Exclusions:
The following sensitive attributes are **strictly forbidden** from appearing in shadow events, logs, and telemetry:
- **Primary Account Numbers (PAN)** / Raw Card Numbers (only sanitized masked prefixes like `Visa •• 1234` are ever referenced in feature derivation).
- **Card Verification Values (CVV / CVC)**.
- **Passwords, API tokens, and session secrets**.
- **Full IP Addresses** (only anonymization binary flags are derived).
- **Personally Identifiable Information (PII)**: Cardholder legal names, physical addresses, and email strings.

---

## 4. Observability & Telemetry Metrics

The shadow coordinator maintains atomic thread-safe counters:
- `total_shadow_requests`: Total evaluations dispatched to shadow mode.
- `successful_predictions`: Evaluations resulting in a valid continuous score $[0.0, 1.0]$.
- `model_unavailable_count`: Invocations where no approved backend was registered.
- `invalid_responses_count`: Requests rejected due to schema, bounds, or non-finite inputs.
- `timeout_count`: Evaluations exceeding bounded execution window (50ms).
- `backend_error_count`: Unhandled exceptions caught from backend execution.
- `disabled_or_skipped_count`: Invocations bypassed due to `shadowModeEnabled == false`.
- `kill_switch_triggered_count`: Invocations halted by active emergency kill switch.

---

## 5. Offline Comparison Methodology

### 5.1 Disagreement Matrix
Shadow predictions and live rule verdicts are analyzed across four operational quadrants:

| Quadrant | Live Rule Verdict | Shadow Model Prediction ($\ge 0.55$) | Interpretation |
|---|---|---|---|
| **Consensus Clean** | `APPROVED` | Low Risk ($< 0.55$) | Both engines agree transaction appears legitimate. |
| **Consensus Flagged** | `CHALLENGE_3DS` / `AUTO_BLOCKED` | High Risk ($\ge 0.55$) | Both engines agree transaction exhibits elevated threat indicators. |
| **Model Divergence** | `APPROVED` | High Risk ($\ge 0.55$) | Candidate for false positive audit or proactive fraud catch. |
| **Rule Divergence** | `CHALLENGE_3DS` / `AUTO_BLOCKED` | Low Risk ($< 0.55$) | Candidate for rule over-alerting audit or model false negative. |

### 5.2 Strict Methodological Safeguards:
1. **No Error Attribution Without Ground Truth**: A disagreement between the model and the heuristic engine is a divergence, **never a confirmed error**.
2. **Prohibition of Unverified Metrics**: Precision, Recall, F1-Score, ROC-AUC, and PR-AUC **must not be calculated** against unverified live decisions, analyst clicks, or the mere absence of a customer dispute.
3. **Label Reconciliation via Stable Key**: Shadow events retain `transaction_id`. When independent dispute events arrive (30-90 days post-settlement), offline batch jobs join `ShadowInferenceEvent` against `transaction_labels` where `current_state IN ('CONFIRMED_FRAUD', 'CONFIRMED_LEGITIMATE')` and `evidence_event_id IS NOT NULL`.
4. **Duplicate Handling**: Multiple evaluations for the same transaction ID are indexed deterministically; the most recent shadow event is preserved in the audit index while all raw events reside in the chronological ring buffer.
