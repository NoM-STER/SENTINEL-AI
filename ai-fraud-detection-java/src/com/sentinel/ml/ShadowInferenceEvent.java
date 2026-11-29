package com.sentinel.ml;

import java.io.Serializable;
import java.util.UUID;

/**
 * Structured, privacy-conscious shadow inference event.
 *
 * Privacy Guarantees:
 * - NO raw card numbers (PAN).
 * - NO CVV / security codes.
 * - NO authentication secrets / passwords.
 * - NO full IP addresses.
 * - NO personally identifiable customer names.
 *
 * Captures only strictly necessary telemetry for offline shadow comparison.
 */
public class ShadowInferenceEvent implements Serializable {
    private static final long serialVersionUID = 1L;

    private final String eventId;
    private final long timestampMs;
    private final String contractVersion;
    private final String schemaVersion;
    private final String transactionId;
    private final String modelId;
    private final String modelVersion;
    private final InferenceStatus inferenceStatus;
    private final Double fraudRiskScore; // Strictly null if status != SUCCESS
    private final Double calibratedProbability; // Strictly null if uncalibrated
    private final double latencyMs;
    private final String failureCategory; // Nullable; e.g. ERR_MODEL_UNAVAILABLE, ERR_TIMEOUT
    private final String failureMessage; // Nullable; sanitized diagnostic detail

    // Safe live decision outcome for offline comparison
    private final String liveVerdict; // e.g. "APPROVED", "CHALLENGE_3DS", "AUTO_BLOCKED"
    private final int liveRiskScore; // e.g. 15
    private final String liveDominantThreat; // e.g. "Baseline Spending Alignment"

    public ShadowInferenceEvent(String eventId, long timestampMs, String contractVersion,
                                String schemaVersion, String transactionId, String modelId,
                                String modelVersion, InferenceStatus inferenceStatus,
                                Double fraudRiskScore, Double calibratedProbability,
                                double latencyMs, String failureCategory, String failureMessage,
                                String liveVerdict, int liveRiskScore, String liveDominantThreat) {
        this.eventId = eventId != null ? eventId : UUID.randomUUID().toString();
        this.timestampMs = timestampMs > 0 ? timestampMs : System.currentTimeMillis();
        this.contractVersion = contractVersion != null ? contractVersion : NativeInferenceContract.CONTRACT_VERSION;
        this.schemaVersion = schemaVersion != null ? schemaVersion : NativeInferenceContract.SCHEMA_VERSION;
        this.transactionId = transactionId != null ? transactionId : "UNKNOWN_TX";
        this.modelId = modelId != null ? modelId : "none";
        this.modelVersion = modelVersion != null ? modelVersion : "none";
        this.inferenceStatus = inferenceStatus != null ? inferenceStatus : InferenceStatus.DISABLED;

        // Invariant: Never allow a score if status is not SUCCESS
        if (this.inferenceStatus != InferenceStatus.SUCCESS) {
            this.fraudRiskScore = null;
            this.calibratedProbability = null;
        } else {
            this.fraudRiskScore = fraudRiskScore;
            this.calibratedProbability = calibratedProbability;
        }

        this.latencyMs = latencyMs;
        this.failureCategory = failureCategory;
        this.failureMessage = failureMessage;
        this.liveVerdict = liveVerdict != null ? liveVerdict : "UNRECORDED";
        this.liveRiskScore = liveRiskScore;
        this.liveDominantThreat = liveDominantThreat != null ? liveDominantThreat : "None";
    }

    public String getEventId() { return eventId; }
    public long getTimestampMs() { return timestampMs; }
    public String getContractVersion() { return contractVersion; }
    public String getSchemaVersion() { return schemaVersion; }
    public String getTransactionId() { return transactionId; }
    public String getModelId() { return modelId; }
    public String getModelVersion() { return modelVersion; }
    public InferenceStatus getInferenceStatus() { return inferenceStatus; }
    public Double getFraudRiskScore() { return fraudRiskScore; }
    public Double getCalibratedProbability() { return calibratedProbability; }
    public double getLatencyMs() { return latencyMs; }
    public String getFailureCategory() { return failureCategory; }
    public String getFailureMessage() { return failureMessage; }
    public String getLiveVerdict() { return liveVerdict; }
    public int getLiveRiskScore() { return liveRiskScore; }
    public String getLiveDominantThreat() { return liveDominantThreat; }

    public boolean isPredictionAvailable() {
        return inferenceStatus == InferenceStatus.SUCCESS && fraudRiskScore != null;
    }

    @Override
    public String toString() {
        return "ShadowInferenceEvent{" +
                "eventId='" + eventId + '\'' +
                ", txId='" + transactionId + '\'' +
                ", status=" + inferenceStatus +
                ", score=" + fraudRiskScore +
                ", liveVerdict='" + liveVerdict + '\'' +
                ", liveScore=" + liveRiskScore +
                ", latencyMs=" + String.format("%.2f", latencyMs) +
                '}';
    }
}
