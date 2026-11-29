# SENTINEL AI ML — Native Reusable ML Component Architecture

**Document Version:** 1.0.0  
**Status:** Approved Architectural Specification  
**Design Objective:** Completely decoupled, embeddable machine learning scoring engine.

---

## 1. Architectural Principles & Isolation

The native ML component is architected as an **independent, zero-dependency inference library** (`sentinel-ml-engine`). It is strictly decoupled from:
- Java Swing and UI components (`FraudDetectionDashboard.java`, `LoginDialog.java`).
- SQLite, JDBC, and persistence layers (`DatabaseConnectionFactory.java`, `TransactionDAO.java`).
- Existing heuristic rule implementations (`AmountSpikeDetector.java`, etc.).

This allows the ML component to be embedded in SENTINEL AI's Java desktop app today, and subsequently deployed into cloud microservices (Spring Boot, Quarkus), serverless functions, or stream processors (Kafka, Apache Flink) without code modifications.

```text
+-----------------------------------------------------------------------------------------+
|                                HOST APPLICATION BOUNDARY                                |
|                                                                                         |
|  [SENTINEL Swing App]       [Spring Boot Backend]       [Kafka Stream Consumer]         |
|           |                           |                            |                    |
|           +---------------------------+----------------------------+                    |
|                                       |                                                 |
|                                       v                                                 |
|                   +---------------------------------------+                             |
|                   |        Feature Extraction Adapter     |                             |
|                   |  (Maps Host Entities to Native POJO)  |                             |
|                   +---------------------------------------+                             |
+---------------------------------------|-------------------------------------------------+
                                        | (Passes NativeTransactionFeatures)
                                        v
+-----------------------------------------------------------------------------------------+
|                         INDEPENDENT ML ENGINE (sentinel-ml-engine)                      |
|                                                                                         |
|                 +-------------------------------------------+                           |
|                 |       Schema Validator & Input Guard      |                           |
|                 +-------------------------------------------+                           |
|                                       |                                                 |
|                                       v                                                 |
|                 +-------------------------------------------+                           |
|                 |      ONNX Runtime Java Inference Core     |                           |
|                 |         (Microsoft ONNX Runtime)          |                           |
|                 +-------------------------------------------+                           |
|                                       |                                                 |
|                                       v                                                 |
|                 +-------------------------------------------+                           |
|                 |     Threshold Engine & Decision Logic     |                           |
|                 +-------------------------------------------+                           |
|                                       |                                                 |
|                                       v                                                 |
|                 +-------------------------------------------+                           |
|                 |       NativeRiskPrediction (Output)       |                           |
|                 +-------------------------------------------+                           |
+-----------------------------------------------------------------------------------------+
```

---

## 2. Feature Input Contract & Versioning

The ML component exposes a strongly-typed, immutable Java data contract (`record` or final POJO). It does not accept database entities or raw HTTP payloads directly.

### A. Java Data Contract (`NativeTransactionFeatures.java`):
```java
package com.sentinel.ml.contract;

import java.io.Serializable;

/**
 * Immutable input tensor representation for Sentinel Native ML models.
 * Completely independent of database schemas or UI models.
 */
public record NativeTransactionFeatures(
        String schemaVersion,      // e.g. "2.0.0"
        float amount,              // Monetary value (> 0.0)
        float amountZscore,        // Baseline Z-score ([-5.0, 50.0], default 0.0)
        int txVelocity60s,         // Count in rolling 60s (>= 1)
        int isVpnTor,              // Anonymized proxy indicator (0 or 1)
        int deviceTrustMatch,      // Hardware trust code (-1, 0, 1)
        int impossibleTravelFlag,  // Physical velocity violation (0 or 1)
        int cardNetworkCode,       // Discrete card brand code (0 to 4)
        int utcHourOfDay,          // Global hour index (0 to 23)
        int utcDayOfWeek           // Global day index (1 = Monday to 7 = Sunday)
) implements Serializable {

    public static final String CURRENT_SCHEMA_VERSION = "2.0.0";

    public float[] toFloatTensor() {
        return new float[]{
                amount,
                amountZscore,
                (float) txVelocity60s,
                (float) isVpnTor,
                (float) deviceTrustMatch,
                (float) impossibleTravelFlag,
                (float) cardNetworkCode,
                (float) utcHourOfDay,
                (float) utcDayOfWeek
        };
    }
}
```

### B. Schema Versioning Protocol:
- The contract includes a `schemaVersion` string (`"2.0.0"`).
- Major version increments indicate breaking feature changes or dimension adjustments.
- The inference engine validates `schemaVersion` upon initialization; incompatible payloads are rejected immediately.

---

## 3. Model Artifacts & Bundling

The model bundle is self-contained and versioned as a distinct package:

```text
artifacts/native_model_bundle/
├── model.onnx                     # Serialized ONNX tree graph (float32 input shape [1, 9])
├── model_metadata.json            # Model lineage, threshold cutoffs, dependency versions
└── signature.sha256               # Cryptographic integrity checksum
```

### `model_metadata.json` Schema:
```json
{
  "model_name": "sentinel_native_classifier",
  "model_version": "2.0.0",
  "format": "ONNX",
  "onnx_opset": 17,
  "input_tensor_name": "features",
  "input_shape": [1, 9],
  "output_tensor_name": "probabilities",
  "decision_thresholds": {
    "review_threshold": 0.2250,
    "block_threshold": 0.5800,
    "target_fpr": 0.0100
  },
  "feature_order": [
    "amount",
    "amount_zscore",
    "tx_velocity_60s",
    "is_vpn_tor",
    "device_trust_match",
    "impossible_travel_flag",
    "card_network_code",
    "utc_hour_of_day",
    "utc_day_of_week"
  ]
}
```

---

## 4. Prediction Output Contract

The engine returns an objective, immutable prediction record:

```java
package com.sentinel.ml.contract;

import java.util.List;

public record NativeRiskPrediction(
        String modelVersion,
        double rawProbability,        // Continuous probability in [0.0, 1.0]
        int scaledRiskScore,          // Scaled integer score in [1, 99] for UI compatibility
        VerdictRecommendation verdict, // APPROVED, CHALLENGE_3DS, AUTO_BLOCKED
        double latencyMs,             // Model execution time in milliseconds
        List<FeatureContribution> topContributions
) {
    public enum VerdictRecommendation {
        APPROVED,
        CHALLENGE_3DS,
        AUTO_BLOCKED
    }

    public record FeatureContribution(
            String featureName,
            double impactValue,
            boolean riskIncreasing
    ) {}
}
```

---

## 5. Input Validation & Cold-Start Fault Tolerance

The component enforces strict fail-safe validation rules before passing data to the ONNX runtime:

1. **Amount Invariant:** If `amount <= 0.0`, throw `IllegalArgumentException` (negative or zero payments are invalid).
2. **Cold-Start Z-Score:** If customer has no prior transaction history (`transactionCount == 0`), `amountZscore` is clamped to `0.0` (neutral deviation).
3. **Velocity Invariant:** If `txVelocity60s < 1`, clamp to `1` (the current transaction is at least count 1).
4. **Hour & Day Invariants:** Clamped to $[0, 23]$ and $[1, 7]$ respectively.

---

## 6. Model Loading & Graceful Failure Behavior (Circuit Breaker)

In high-availability fraud systems, **a model loading failure or prediction crash must never bring down payment processing**.

### Circuit Breaker Implementation Pattern:
```java
public class SentinelMlEngine {

    private final OrtEnvironment environment;
    private final OrtSession session;
    private final boolean isOperational;

    public SentinelMlEngine(Path modelPath, Path metadataPath) {
        OrtSession tempSession = null;
        OrtEnvironment tempEnv = null;
        boolean ready = false;
        try {
            tempEnv = OrtEnvironment.getEnvironment();
            OrtSession.SessionOptions opts = new OrtSession.SessionOptions();
            opts.setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT);
            opts.setIntraOpNumThreads(2);
            tempSession = tempEnv.createSession(modelPath.toString(), opts);
            ready = true;
        } catch (Exception e) {
            logger.error("Failed to initialize ONNX ML model. Fallback mode active.", e);
        }
        this.environment = tempEnv;
        this.session = tempSession;
        this.isOperational = ready;
    }

    public NativeRiskPrediction score(NativeTransactionFeatures features) {
        if (!isOperational) {
            // Graceful fallback: return neutral risk attribution without throwing exceptions
            return new NativeRiskPrediction("fallback-offline", 0.15, 15, 
                    VerdictRecommendation.APPROVED, 0.0, List.of());
        }
        // Run ONNX inference...
    }
}
```

### Failure Modes & Responses:
- **Missing or Corrupted ONNX File:** Engine logs error, enters `DEGRADED_PASS` mode, and signals `isOperational() == false`. Host application rules continue uninterrupted.
- **Inference Runtime Exception:** Caught internally; returns fallback response with 0 ms latency impact.
- **Out-of-Memory / Thread Starvation:** Handled by thread pool limits; does not block the caller's thread.

---

## 7. Integration with SENTINEL AI's Heuristic Ensemble

The ML component integrates cleanly into SENTINEL AI by implementing the existing `FraudDetector` interface:

```java
package com.sentinel.model.detectors;

import com.sentinel.ml.contract.*;
import com.sentinel.model.*;

public class MachineLearningRiskDetector extends BaseFraudDetector {

    private final SentinelMlEngine mlEngine;

    public MachineLearningRiskDetector(SentinelMlEngine mlEngine, double weight) {
        super("Sentinel Neural Risk Classifier", weight);
        this.mlEngine = mlEngine;
    }

    @Override
    public FeatureAttribution evaluate(Transaction transaction, UserProfile profile) {
        // 1. Adapter maps domain entities to native feature contract
        NativeTransactionFeatures features = NativeFeatureAdapter.extract(transaction, profile);

        // 2. Evaluate independent ML engine
        NativeRiskPrediction prediction = mlEngine.score(features);

        // 3. Convert ML score into ensemble FeatureAttribution
        double impactPoints = (prediction.scaledRiskScore() - 15.0) * weight;
        boolean isIncreasing = prediction.scaledRiskScore() >= 55;

        return new FeatureAttribution(
                getDetectorName(),
                impactPoints,
                isIncreasing,
                String.format("AI Probability: %.1f%% (Model %s)", 
                        prediction.rawProbability() * 100.0, prediction.modelVersion())
        );
    }
}
```

### Ensemble Coexistence:
1. **Rule Independence:** `AmountSpikeDetector`, `DeviceFingerprintDetector`, `GeoLocationAnomalyDetector`, and `VelocityAnomalyDetector` continue to evaluate hard business constraints (Tor exit nodes, blacklisted devices).
2. **Transparent Aggregation:** `CompositeEnsembleDetector` adds the ML detector's attribution score to `rawRiskScore`.
3. **Single Source of Truth:** `FraudDetectionDashboard` displays the ML attribution alongside heuristic attributions in the Forensic Investigation Queue and Model Analytics workspace.
