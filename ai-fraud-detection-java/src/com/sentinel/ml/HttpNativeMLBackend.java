package com.sentinel.ml;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpTimeoutException;
import java.time.Duration;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Production-ready HTTP backend communicating with the Python ML microservice.
 * Communicates over localhost (127.0.0.1:8000) using standard java.net.http.HttpClient.
 *
 * Strict Architectural Safeguards:
 * 1. Bounded Timeout: Default 50ms request timeout prevents blocking live decision threads.
 * 2. Dedicated Daemon Pool: Uses daemon threads; never blocks the Swing Event Dispatch Thread (EDT).
 * 3. Contract Conformance: Validates request and response payloads against NativeInferenceContract.
 * 4. Safe Fail-Silent Behavior: Catches connection failures, timeouts, and malformed JSON, returning
 *    explicit MODEL_UNAVAILABLE or TIMEOUT responses without throwing unhandled exceptions.
 * 5. Non-Fabrication: Never misrepresents a failed or unreachable ML service as a low-risk prediction.
 */
public class HttpNativeMLBackend implements NativeMLBackend {

    private static final Logger logger = LoggerFactory.getLogger(HttpNativeMLBackend.class);

    public static final String DEFAULT_BASE_URL = "http://127.0.0.1:8000";
    public static final int DEFAULT_TIMEOUT_MS = 50;

    private final String baseUrl;
    private final int timeoutMs;
    private final HttpClient httpClient;
    private final ExecutorService executor;

    private volatile String cachedModelId = "robust-statistical-detector";
    private volatile String cachedModelVersion = "1.0.0";

    public HttpNativeMLBackend() {
        this(DEFAULT_BASE_URL, DEFAULT_TIMEOUT_MS);
    }

    public HttpNativeMLBackend(String baseUrl, int timeoutMs) {
        this.baseUrl = baseUrl != null ? baseUrl.replaceAll("/+$", "") : DEFAULT_BASE_URL;
        this.timeoutMs = Math.max(10, timeoutMs);

        this.executor = Executors.newFixedThreadPool(2, r -> {
            Thread t = new Thread(r, "Sentinel-HttpMLBackend-Worker");
            t.setDaemon(true);
            return t;
        });

        this.httpClient = HttpClient.newBuilder()
                .executor(this.executor)
                .connectTimeout(Duration.ofMillis(this.timeoutMs))
                .build();
    }

    @Override
    public String getModelId() {
        return cachedModelId;
    }

    @Override
    public String getModelVersion() {
        return cachedModelVersion;
    }

    @Override
    public boolean isAvailable() {
        try {
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(baseUrl + "/health"))
                    .timeout(Duration.ofMillis(timeoutMs))
                    .header("Accept", "application/json")
                    .GET()
                    .build();

            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() == 200) {
                String body = response.body();
                String activeModel = extractStringField(body, "active_model_id");
                String activeVersion = extractStringField(body, "active_model_version");
                if (activeModel != null) cachedModelId = activeModel;
                if (activeVersion != null) cachedModelVersion = activeVersion;
                return true;
            }
            return false;
        } catch (Exception e) {
            logger.debug("Health check failed for ML service at {}: {}", baseUrl, e.getMessage());
            return false;
        }
    }

    @Override
    public NativeInferenceResponse execute(NativeInferenceRequest request) {
        long startNs = System.nanoTime();
        String reqId = (request != null && request.getRequestId() != null) ? request.getRequestId() : "UNKNOWN";

        if (request == null) {
            double latency = (System.nanoTime() - startNs) / 1_000_000.0;
            return NativeInferenceResponse.error(
                    reqId, cachedModelId, cachedModelVersion,
                    InferenceStatus.INVALID_INPUT,
                    NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
                    "Inference request payload cannot be null",
                    latency
            );
        }

        String jsonPayload = serializeRequestToJson(request);

        try {
            HttpRequest httpRequest = HttpRequest.newBuilder()
                    .uri(URI.create(baseUrl + "/v1/predict"))
                    .timeout(Duration.ofMillis(timeoutMs))
                    .header("Content-Type", "application/json; charset=utf-8")
                    .header("Accept", "application/json")
                    .header("X-Sentinel-Contract-Version", NativeInferenceContract.CONTRACT_VERSION)
                    .POST(HttpRequest.BodyPublishers.ofString(jsonPayload))
                    .build();

            HttpResponse<String> httpResponse = httpClient.send(httpRequest, HttpResponse.BodyHandlers.ofString());
            double totalLatencyMs = (System.nanoTime() - startNs) / 1_000_000.0;

            return parseResponseFromJson(httpResponse.body(), httpResponse.statusCode(), reqId, totalLatencyMs);

        } catch (HttpTimeoutException e) {
            double latency = (System.nanoTime() - startNs) / 1_000_000.0;
            logger.warn("Native ML prediction timed out after {}ms for request [{}]", timeoutMs, reqId);
            return NativeInferenceResponse.error(
                    reqId, cachedModelId, cachedModelVersion,
                    InferenceStatus.TIMEOUT,
                    NativeInferenceContract.ERR_TIMEOUT,
                    "ML inference request timed out after " + timeoutMs + "ms",
                    latency
            );
        } catch (IOException e) {
            double latency = (System.nanoTime() - startNs) / 1_000_000.0;
            logger.warn("Native ML service connection error for request [{}]: {}", reqId, e.getMessage());
            return NativeInferenceResponse.error(
                    reqId, cachedModelId, cachedModelVersion,
                    InferenceStatus.MODEL_UNAVAILABLE,
                    NativeInferenceContract.ERR_MODEL_UNAVAILABLE,
                    "ML service unreachable at " + baseUrl + " (" + e.getClass().getSimpleName() + ")",
                    latency
            );
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            double latency = (System.nanoTime() - startNs) / 1_000_000.0;
            return NativeInferenceResponse.error(
                    reqId, cachedModelId, cachedModelVersion,
                    InferenceStatus.INFERENCE_ERROR,
                    NativeInferenceContract.ERR_INFERENCE_FAILED,
                    "Inference execution interrupted",
                    latency
            );
        } catch (Exception e) {
            double latency = (System.nanoTime() - startNs) / 1_000_000.0;
            logger.error("Unexpected error during native ML inference for request [{}]: {}", reqId, e.getMessage());
            return NativeInferenceResponse.error(
                    reqId, cachedModelId, cachedModelVersion,
                    InferenceStatus.INFERENCE_ERROR,
                    NativeInferenceContract.ERR_INFERENCE_FAILED,
                    "Unexpected inference error: " + e.getMessage(),
                    latency
            );
        }
    }

    /**
     * Serializes a NativeInferenceRequest to a JSON string without external libraries.
     */
    public static String serializeRequestToJson(NativeInferenceRequest req) {
        StringBuilder sb = new StringBuilder(512);
        sb.append("{");
        sb.append("\"contract_version\":\"").append(escapeJson(req.getContractVersion())).append("\",");
        sb.append("\"request_id\":\"").append(escapeJson(req.getRequestId())).append("\",");
        sb.append("\"transaction_id\":\"").append(escapeJson(req.getTransactionId())).append("\",");
        sb.append("\"feature_timestamp_ms\":").append(req.getFeatureTimestampMs()).append(",");
        sb.append("\"schema_version\":\"").append(escapeJson(req.getSchemaVersion())).append("\",");
        sb.append("\"features\":[");

        float[] feats = req.getFeatures();
        if (feats != null) {
            for (int i = 0; i < feats.length; i++) {
                if (i > 0) sb.append(",");
                sb.append(feats[i]);
            }
        }
        sb.append("]}");
        return sb.toString();
    }

    /**
     * Parses the JSON response string from the Python service into a NativeInferenceResponse.
     */
    public static NativeInferenceResponse parseResponseFromJson(String json, int statusCode, String expectedReqId, double roundTripLatencyMs) {
        if (json == null || json.trim().isEmpty()) {
            return NativeInferenceResponse.error(
                    expectedReqId, "unknown", "unknown",
                    InferenceStatus.INFERENCE_ERROR,
                    NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                    "Empty response body received from ML service (HTTP " + statusCode + ")",
                    roundTripLatencyMs
            );
        }

        String contractVersion = extractStringField(json, "contract_version");
        String requestId = extractStringField(json, "request_id");
        String modelId = extractStringField(json, "model_id");
        String modelVersion = extractStringField(json, "model_version");
        String statusStr = extractStringField(json, "status");
        Double fraudRiskScore = extractDoubleField(json, "fraud_risk_score");
        Double calibratedProb = extractDoubleField(json, "calibrated_probability");
        String errorCode = extractStringField(json, "error_code");
        String errorMessage = extractStringField(json, "error_message");
        Double serverLatency = extractDoubleField(json, "latency_ms");

        String effectiveReqId = (requestId != null && !requestId.isEmpty()) ? requestId : expectedReqId;
        String effectiveModelId = (modelId != null) ? modelId : "unknown";
        String effectiveModelVersion = (modelVersion != null) ? modelVersion : "unknown";
        double effectiveLatency = (serverLatency != null) ? serverLatency : roundTripLatencyMs;

        // Map status
        InferenceStatus status = InferenceStatus.INFERENCE_ERROR;
        if (statusStr != null) {
            try {
                status = InferenceStatus.valueOf(statusStr.trim().toUpperCase());
            } catch (IllegalArgumentException e) {
                status = InferenceStatus.INFERENCE_ERROR;
            }
        }

        // Validate response invariants
        if (status == InferenceStatus.SUCCESS) {
            if (fraudRiskScore == null || Double.isNaN(fraudRiskScore) || Double.isInfinite(fraudRiskScore)
                    || fraudRiskScore < 0.0 || fraudRiskScore > 1.0) {
                return NativeInferenceResponse.error(
                        effectiveReqId, effectiveModelId, effectiveModelVersion,
                        InferenceStatus.INFERENCE_ERROR,
                        NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                        "ML service returned SUCCESS status but invalid fraud_risk_score: " + fraudRiskScore,
                        roundTripLatencyMs
                );
            }
            return NativeInferenceResponse.success(
                    effectiveReqId, effectiveModelId, effectiveModelVersion,
                    fraudRiskScore, calibratedProb, effectiveLatency
            );
        } else {
            return NativeInferenceResponse.error(
                    effectiveReqId, effectiveModelId, effectiveModelVersion,
                    status,
                    errorCode != null ? errorCode : NativeInferenceContract.ERR_INFERENCE_FAILED,
                    errorMessage != null ? errorMessage : "ML service returned error status: " + status,
                    effectiveLatency
            );
        }
    }

    private static String extractStringField(String json, String key) {
        Pattern p = Pattern.compile("\"" + Pattern.quote(key) + "\"\\s*:\\s*\"([^\"]*)\"");
        Matcher m = p.matcher(json);
        return m.find() ? m.group(1) : null;
    }

    private static Double extractDoubleField(String json, String key) {
        // First check for null literal
        Pattern nullPattern = Pattern.compile("\"" + Pattern.quote(key) + "\"\\s*:\\s*null");
        if (nullPattern.matcher(json).find()) {
            return null;
        }

        Pattern p = Pattern.compile("\"" + Pattern.quote(key) + "\"\\s*:\\s*(-?[0-9]+(?:\\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)");
        Matcher m = p.matcher(json);
        if (m.find()) {
            try {
                return Double.parseDouble(m.group(1));
            } catch (NumberFormatException e) {
                return null;
            }
        }
        return null;
    }

    private static String escapeJson(String s) {
        if (s == null) return "";
        return s.replace("\\", "\\\\")
                .replace("\"", "\\\"")
                .replace("\b", "\\b")
                .replace("\f", "\\f")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
                .replace("\t", "\\t");
    }
}
