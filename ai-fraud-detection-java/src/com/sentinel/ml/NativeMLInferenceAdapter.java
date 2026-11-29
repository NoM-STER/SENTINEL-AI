package com.sentinel.ml;

import java.util.concurrent.*;

/**
 * Isolated Native ML Inference Adapter for SENTINEL AI.
 *
 * Strict Architectural Safeguards:
 * 1. Inactive by default: `isEnabled() == false`.
 * 2. Separate from rule detectors: Not registered in `CompositeEnsembleDetector` or `FraudDetectionEngine`.
 * 3. Threshold preservation: Zero modification to existing approval, challenge, or blocking thresholds.
 * 4. Bounded execution: Configurable timeout (default 50ms) using a dedicated daemon executor.
 * 5. Strict schema validation: Rejects non-finite values (NaN/Inf), invalid ranges, or mismatched schema versions.
 * 6. Non-fabrication: Inference failures strictly yield null risk scores and explicit error codes.
 */
public class NativeMLInferenceAdapter {

    private volatile boolean enabled = false;
    private volatile int timeoutMs = 50;
    private final NativeMLBackend backend;
    private final ExecutorService executor;

    public NativeMLInferenceAdapter() {
        this(null, 50);
    }

    public NativeMLInferenceAdapter(NativeMLBackend backend) {
        this(backend, 50);
    }

    public NativeMLInferenceAdapter(NativeMLBackend backend, int timeoutMs) {
        this.backend = backend;
        this.timeoutMs = Math.max(1, timeoutMs);
        this.executor = Executors.newCachedThreadPool(r -> {
            Thread t = new Thread(r, "Sentinel-NativeML-Inference");
            t.setDaemon(true);
            return t;
        });
    }

    public boolean isEnabled() {
        return enabled;
    }

    public void setEnabled(boolean enabled) {
        this.enabled = enabled;
    }

    public int getTimeoutMs() {
        return timeoutMs;
    }

    public void setTimeoutMs(int timeoutMs) {
        this.timeoutMs = Math.max(1, timeoutMs);
    }

    public NativeMLBackend getBackend() {
        return backend;
    }

    /**
     * Executes inference for a validated request.
     * Guaranteed to return a valid NativeInferenceResponse without throwing unhandled exceptions.
     */
    public NativeInferenceResponse predict(NativeInferenceRequest request) {
        long start = System.nanoTime();
        String reqId = (request != null && request.getRequestId() != null) ? request.getRequestId() : "UNKNOWN";
        String modelId = backend != null ? backend.getModelId() : "none";
        String modelVersion = backend != null ? backend.getModelVersion() : "none";

        // 1. Adapter inactive check (Requirement: disabled by default)
        if (!enabled) {
            double latency = (System.nanoTime() - start) / 1_000_000.0;
            return NativeInferenceResponse.error(
                    reqId,
                    modelId,
                    modelVersion,
                    InferenceStatus.DISABLED,
                    NativeInferenceContract.ERR_ADAPTER_DISABLED,
                    "Native ML inference adapter is disabled by default; live decision pipeline is unperturbed",
                    latency
            );
        }

        // 2. Request null check
        if (request == null) {
            double latency = (System.nanoTime() - start) / 1_000_000.0;
            return NativeInferenceResponse.error(
                    reqId,
                    modelId,
                    modelVersion,
                    InferenceStatus.INVALID_INPUT,
                    NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
                    "Request cannot be null",
                    latency
            );
        }

        // 3. Schema & contract validation
        String validationError = request.validate();
        if (validationError != null) {
            double latency = (System.nanoTime() - start) / 1_000_000.0;
            InferenceStatus status = InferenceStatus.INVALID_INPUT;
            String errCode = NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS;

            if (validationError.contains("contract version")) {
                status = InferenceStatus.INCOMPATIBLE_VERSION;
                errCode = NativeInferenceContract.ERR_CONTRACT_VERSION_MISMATCH;
            } else if (validationError.contains("schema version")) {
                status = InferenceStatus.INCOMPATIBLE_VERSION;
                errCode = NativeInferenceContract.ERR_SCHEMA_VERSION_MISMATCH;
            } else if (validationError.contains("non-finite")) {
                errCode = NativeInferenceContract.ERR_NON_FINITE_INPUT;
            } else if (validationError.contains("feature count")) {
                errCode = NativeInferenceContract.ERR_INVALID_FEATURE_COUNT;
            }

            return NativeInferenceResponse.error(
                    reqId,
                    modelId,
                    modelVersion,
                    status,
                    errCode,
                    validationError,
                    latency
            );
        }

        // 4. Backend availability check
        if (backend == null || !backend.isAvailable()) {
            double latency = (System.nanoTime() - start) / 1_000_000.0;
            return NativeInferenceResponse.error(
                    reqId,
                    modelId,
                    modelVersion,
                    InferenceStatus.MODEL_UNAVAILABLE,
                    NativeInferenceContract.ERR_MODEL_UNAVAILABLE,
                    "Inference backend is null or unavailable",
                    latency
            );
        }

        // 5. Bounded timeout execution
        Future<NativeInferenceResponse> future = executor.submit(() -> backend.execute(request));
        try {
            NativeInferenceResponse response = future.get(timeoutMs, TimeUnit.MILLISECONDS);
            double totalLatency = (System.nanoTime() - start) / 1_000_000.0;

            // 6. Output validation: verify response invariants
            if (response == null) {
                return NativeInferenceResponse.error(
                        reqId,
                        modelId,
                        modelVersion,
                        InferenceStatus.INFERENCE_ERROR,
                        NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                        "Backend returned null response",
                        totalLatency
                );
            }

            // Verify correlation ID
            if (!reqId.equals(response.getRequestId())) {
                return NativeInferenceResponse.error(
                        reqId,
                        modelId,
                        modelVersion,
                        InferenceStatus.INFERENCE_ERROR,
                        NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                        "Response correlation ID mismatch: expected " + reqId + " got " + response.getRequestId(),
                        totalLatency
                );
            }

            // Verify score bounds if SUCCESS
            if (response.getStatus() == InferenceStatus.SUCCESS) {
                Double score = response.getFraudRiskScore();
                if (score == null || score.isNaN() || score.isInfinite() || score < 0.0 || score > 1.0) {
                    return NativeInferenceResponse.error(
                            reqId,
                            modelId,
                            modelVersion,
                            InferenceStatus.INFERENCE_ERROR,
                            NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                            "Backend returned invalid fraud risk score: " + score + " (must be finite [0.0, 1.0])",
                            totalLatency
                    );
                }
            }

            return response;

        } catch (TimeoutException e) {
            future.cancel(true);
            double latency = (System.nanoTime() - start) / 1_000_000.0;
            return NativeInferenceResponse.error(
                    reqId,
                    modelId,
                    modelVersion,
                    InferenceStatus.TIMEOUT,
                    NativeInferenceContract.ERR_TIMEOUT,
                    "Inference exceeded timeout of " + timeoutMs + " ms",
                    latency
            );
        } catch (Exception e) {
            double latency = (System.nanoTime() - start) / 1_000_000.0;
            return NativeInferenceResponse.error(
                    reqId,
                    modelId,
                    modelVersion,
                    InferenceStatus.INFERENCE_ERROR,
                    NativeInferenceContract.ERR_INFERENCE_FAILED,
                    "Inference failed with exception: " + e.getMessage(),
                    latency
            );
        }
    }
}
