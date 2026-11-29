package com.sentinel.ml;

import java.io.Serializable;
import java.util.Arrays;
import java.util.UUID;

/**
 * Immutable request payload for Native ML Inference.
 * Encapsulates the 9 native features and contract metadata.
 */
public class NativeInferenceRequest implements Serializable {
    private static final long serialVersionUID = 1L;

    private final String contractVersion;
    private final String requestId;
    private final String transactionId;
    private final long featureTimestampMs;
    private final String schemaVersion;
    private final float[] features; // 9 elements in tensor_order

    public NativeInferenceRequest(String contractVersion, String requestId, String transactionId,
                                  long featureTimestampMs, String schemaVersion, float[] features) {
        this.contractVersion = contractVersion;
        this.requestId = requestId != null ? requestId : UUID.randomUUID().toString();
        this.transactionId = transactionId;
        this.featureTimestampMs = featureTimestampMs;
        this.schemaVersion = schemaVersion;
        this.features = features != null ? Arrays.copyOf(features, features.length) : null;
    }

    public String getContractVersion() {
        return contractVersion;
    }

    public String getRequestId() {
        return requestId;
    }

    public String getTransactionId() {
        return transactionId;
    }

    public long getFeatureTimestampMs() {
        return featureTimestampMs;
    }

    public String getSchemaVersion() {
        return schemaVersion;
    }

    public float[] getFeatures() {
        return features != null ? Arrays.copyOf(features, features.length) : null;
    }

    /**
     * Validates structural invariants and feature ranges according to the contract.
     * @return null if valid, or a descriptive error string if invalid.
     */
    public String validate() {
        if (contractVersion == null || !NativeInferenceContract.CONTRACT_VERSION.equals(contractVersion)) {
            return "Unsupported contract version: " + contractVersion + " (expected: " + NativeInferenceContract.CONTRACT_VERSION + ")";
        }
        if (schemaVersion == null || !NativeInferenceContract.SCHEMA_VERSION.equals(schemaVersion)) {
            return "Unsupported schema version: " + schemaVersion + " (expected: " + NativeInferenceContract.SCHEMA_VERSION + ")";
        }
        if (requestId == null || requestId.trim().isEmpty()) {
            return "Request ID cannot be null or empty";
        }
        if (transactionId == null || transactionId.trim().isEmpty()) {
            return "Transaction ID cannot be null or empty";
        }
        if (featureTimestampMs <= 0) {
            return "Feature timestamp must be positive epoch ms: " + featureTimestampMs;
        }
        if (features == null) {
            return "Feature vector cannot be null";
        }
        if (features.length != NativeInferenceContract.FEATURE_COUNT) {
            return "Invalid feature count: " + features.length + " (expected " + NativeInferenceContract.FEATURE_COUNT + ")";
        }

        // Check non-finite values (NaN, +Inf, -Inf)
        for (int i = 0; i < features.length; i++) {
            if (Float.isNaN(features[i]) || Float.isInfinite(features[i])) {
                return "Feature[" + i + "] (" + NativeInferenceContract.FEATURE_NAMES.get(i) + ") is non-finite: " + features[i];
            }
        }

        // Feature 0: amount in [0.01, 1000000.0]
        float amount = features[0];
        if (amount < NativeInferenceContract.AMOUNT_MIN || amount > NativeInferenceContract.AMOUNT_MAX) {
            return "amount out of bounds: " + amount + " (expected [" + NativeInferenceContract.AMOUNT_MIN + ", " + NativeInferenceContract.AMOUNT_MAX + "])";
        }

        // Feature 1: amount_zscore in [-5.0, 50.0]
        float zscore = features[1];
        if (zscore < NativeInferenceContract.AMOUNT_ZSCORE_MIN || zscore > NativeInferenceContract.AMOUNT_ZSCORE_MAX) {
            return "amount_zscore out of bounds: " + zscore + " (expected [" + NativeInferenceContract.AMOUNT_ZSCORE_MIN + ", " + NativeInferenceContract.AMOUNT_ZSCORE_MAX + "])";
        }

        // Feature 2: tx_velocity_60s in [1.0, 1000.0]
        float velocity = features[2];
        if (velocity < NativeInferenceContract.VELOCITY_60S_MIN || velocity > NativeInferenceContract.VELOCITY_60S_MAX) {
            return "tx_velocity_60s out of bounds: " + velocity + " (expected [" + NativeInferenceContract.VELOCITY_60S_MIN + ", " + NativeInferenceContract.VELOCITY_60S_MAX + "])";
        }

        // Feature 3: is_vpn_tor in {0.0, 1.0}
        float vpnTor = features[3];
        if (vpnTor != 0.0f && vpnTor != 1.0f) {
            return "is_vpn_tor invalid discrete value: " + vpnTor + " (expected 0.0 or 1.0)";
        }

        // Feature 4: device_trust_match in {-1.0, 0.0, 1.0}
        float deviceTrust = features[4];
        if (deviceTrust != -1.0f && deviceTrust != 0.0f && deviceTrust != 1.0f) {
            return "device_trust_match invalid discrete value: " + deviceTrust + " (expected -1.0, 0.0, or 1.0)";
        }

        // Feature 5: impossible_travel_flag in {0.0, 1.0}
        float travel = features[5];
        if (travel != 0.0f && travel != 1.0f) {
            return "impossible_travel_flag invalid discrete value: " + travel + " (expected 0.0 or 1.0)";
        }

        // Feature 6: card_network_code in {0.0, 1.0, 2.0, 3.0, 4.0}
        float cardCode = features[6];
        if (cardCode != 0.0f && cardCode != 1.0f && cardCode != 2.0f && cardCode != 3.0f && cardCode != 4.0f) {
            return "card_network_code invalid discrete value: " + cardCode + " (expected 0.0, 1.0, 2.0, 3.0, or 4.0)";
        }

        // Feature 7: utc_hour_of_day in [0.0, 23.0]
        float hour = features[7];
        if (hour < NativeInferenceContract.HOUR_MIN || hour > NativeInferenceContract.HOUR_MAX) {
            return "utc_hour_of_day out of bounds: " + hour + " (expected [" + NativeInferenceContract.HOUR_MIN + ", " + NativeInferenceContract.HOUR_MAX + "])";
        }

        // Feature 8: utc_day_of_week in [1.0, 7.0]
        float day = features[8];
        if (day < NativeInferenceContract.DAY_MIN || day > NativeInferenceContract.DAY_MAX) {
            return "utc_day_of_week out of bounds: " + day + " (expected [" + NativeInferenceContract.DAY_MIN + ", " + NativeInferenceContract.DAY_MAX + "])";
        }

        return null;
    }
}
