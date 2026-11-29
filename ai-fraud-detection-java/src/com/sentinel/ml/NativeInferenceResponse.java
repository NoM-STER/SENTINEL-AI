package com.sentinel.ml;

import java.io.Serializable;

/**
 * Immutable response payload from Native ML Inference.
 * Strictly guarantees that no risk score is fabricated when inference fails.
 */
public class NativeInferenceResponse implements Serializable {
    private static final long serialVersionUID = 1L;

    private final String contractVersion;
    private final String requestId;
    private final String modelId;
    private final String modelVersion;
    private final InferenceStatus status;
    private final Double fraudRiskScore; // Nullable; MUST be null when status != SUCCESS
    private final Double calibratedProbability; // Nullable; null if uncalibrated
    private final String errorCode; // Nullable; populated on error
    private final String errorMessage; // Nullable; populated on error
    private final double latencyMs;

    public NativeInferenceResponse(String contractVersion, String requestId, String modelId,
                                   String modelVersion, InferenceStatus status, Double fraudRiskScore,
                                   Double calibratedProbability, String errorCode, String errorMessage,
                                   double latencyMs) {
        this.contractVersion = contractVersion;
        this.requestId = requestId;
        this.modelId = modelId;
        this.modelVersion = modelVersion;
        this.status = status;
        // Strict invariant: Never allow a risk score when status is not SUCCESS
        if (status != InferenceStatus.SUCCESS) {
            this.fraudRiskScore = null;
            this.calibratedProbability = null;
        } else {
            this.fraudRiskScore = fraudRiskScore;
            this.calibratedProbability = calibratedProbability;
        }
        this.errorCode = errorCode;
        this.errorMessage = errorMessage;
        this.latencyMs = latencyMs;
    }

    public static NativeInferenceResponse success(String requestId, String modelId, String modelVersion,
                                                  double fraudRiskScore, Double calibratedProbability, double latencyMs) {
        return new NativeInferenceResponse(
                NativeInferenceContract.CONTRACT_VERSION,
                requestId,
                modelId,
                modelVersion,
                InferenceStatus.SUCCESS,
                fraudRiskScore,
                calibratedProbability,
                null,
                null,
                latencyMs
        );
    }

    public static NativeInferenceResponse error(String requestId, String modelId, String modelVersion,
                                                InferenceStatus status, String errorCode, String errorMessage,
                                                double latencyMs) {
        return new NativeInferenceResponse(
                NativeInferenceContract.CONTRACT_VERSION,
                requestId,
                modelId,
                modelVersion,
                status,
                null,
                null,
                errorCode,
                errorMessage,
                latencyMs
        );
    }

    public String getContractVersion() { return contractVersion; }
    public String getRequestId() { return requestId; }
    public String getModelId() { return modelId; }
    public String getModelVersion() { return modelVersion; }
    public InferenceStatus getStatus() { return status; }
    public Double getFraudRiskScore() { return fraudRiskScore; }
    public Double getCalibratedProbability() { return calibratedProbability; }
    public String getErrorCode() { return errorCode; }
    public String getErrorMessage() { return errorMessage; }
    public double getLatencyMs() { return latencyMs; }

    public boolean isSuccessful() {
        return status == InferenceStatus.SUCCESS && fraudRiskScore != null;
    }
}
