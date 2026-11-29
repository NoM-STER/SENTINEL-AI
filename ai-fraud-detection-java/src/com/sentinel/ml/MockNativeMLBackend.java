package com.sentinel.ml;

/**
 * Mock native ML backend for synthetic contract testing.
 * Allows simulating success, latency, timeouts, model unavailability, and corrupted outputs.
 */
public class MockNativeMLBackend implements NativeMLBackend {

    private final String modelId;
    private final String modelVersion;
    private boolean available = true;
    private long simulatedDelayMs = 0;
    private Double fixedRiskScore = 0.25;
    private Double fixedCalibratedProbability = null;
    private boolean produceInvalidOutput = false;
    private boolean throwException = false;

    public MockNativeMLBackend() {
        this("mock-native-baseline", "1.0.0");
    }

    public MockNativeMLBackend(String modelId, String modelVersion) {
        this.modelId = modelId;
        this.modelVersion = modelVersion;
    }

    @Override
    public String getModelId() {
        return modelId;
    }

    @Override
    public String getModelVersion() {
        return modelVersion;
    }

    @Override
    public boolean isAvailable() {
        return available;
    }

    public void setAvailable(boolean available) {
        this.available = available;
    }

    public void setSimulatedDelayMs(long simulatedDelayMs) {
        this.simulatedDelayMs = simulatedDelayMs;
    }

    public void setFixedRiskScore(Double fixedRiskScore) {
        this.fixedRiskScore = fixedRiskScore;
    }

    public void setFixedCalibratedProbability(Double fixedCalibratedProbability) {
        this.fixedCalibratedProbability = fixedCalibratedProbability;
    }

    public void setProduceInvalidOutput(boolean produceInvalidOutput) {
        this.produceInvalidOutput = produceInvalidOutput;
    }

    public void setThrowException(boolean throwException) {
        this.throwException = throwException;
    }

    @Override
    public NativeInferenceResponse execute(NativeInferenceRequest request) throws Exception {
        long start = System.nanoTime();
        if (throwException) {
            throw new RuntimeException("Simulated backend internal fault");
        }
        if (simulatedDelayMs > 0) {
            Thread.sleep(simulatedDelayMs);
        }
        double latencyMs = (System.nanoTime() - start) / 1_000_000.0;

        if (produceInvalidOutput) {
            // Return NaN or out-of-bounds score
            return new NativeInferenceResponse(
                    request.getContractVersion(),
                    request.getRequestId(),
                    modelId,
                    modelVersion,
                    InferenceStatus.SUCCESS,
                    Double.NaN,
                    null,
                    null,
                    null,
                    latencyMs
            );
        }

        return NativeInferenceResponse.success(
                request.getRequestId(),
                modelId,
                modelVersion,
                fixedRiskScore != null ? fixedRiskScore : 0.0,
                fixedCalibratedProbability,
                latencyMs
        );
    }
}
