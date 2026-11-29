package com.sentinel.ml;

import com.sentinel.model.DetectionResult;
import com.sentinel.model.Transaction;
import com.sentinel.model.UserProfile;

import java.util.*;
import java.util.concurrent.*;

/**
 * Isolated Shadow-Execution Coordinator for SENTINEL AI.
 *
 * Architecture and Safety Boundaries:
 * 1. Shadow mode is DISABLED by default (shadowModeEnabled = false).
 * 2. Kill switch capability (killSwitchActive = true immediately halts all shadow execution).
 * 3. Strict isolation: live fraud decision path and rule ensemble remain completely unaffected.
 * 4. Bounded in-memory event buffer (maximum 1,000 events) prevents memory leaks.
 * 5. Full exception containment: all backend failures are caught, counted, and never rethrown to live callers.
 * 6. Explicit status tracking: missing or unapproved models yield explicit MODEL_UNAVAILABLE status.
 */
public class ShadowExecutionCoordinator {

    public static final int MAX_EVENT_BUFFER_SIZE = 1000;

    private volatile boolean shadowModeEnabled = false;
    private volatile boolean killSwitchActive = false;

    private final NativeMLInferenceAdapter adapter;
    private final ShadowMetrics metrics = new ShadowMetrics();

    // Bounded thread-safe ring buffer for shadow events
    private final Deque<ShadowInferenceEvent> eventBuffer = new ConcurrentLinkedDeque<>();
    // Deterministic deduplication index mapping transactionId -> latest ShadowInferenceEvent
    private final Map<String, ShadowInferenceEvent> transactionEventIndex = new ConcurrentHashMap<>();

    private final ExecutorService asyncExecutor;

    public ShadowExecutionCoordinator() {
        this(new NativeMLInferenceAdapter(null, 50));
    }

    public ShadowExecutionCoordinator(NativeMLInferenceAdapter adapter) {
        this.adapter = adapter != null ? adapter : new NativeMLInferenceAdapter(null, 50);
        this.asyncExecutor = Executors.newFixedThreadPool(2, r -> {
            Thread t = new Thread(r, "Sentinel-Shadow-Coordinator");
            t.setDaemon(true);
            return t;
        });
    }

    public boolean isShadowModeEnabled() {
        return shadowModeEnabled;
    }

    public synchronized void setShadowModeEnabled(boolean shadowModeEnabled) {
        this.shadowModeEnabled = shadowModeEnabled;
    }

    public boolean isKillSwitchActive() {
        return killSwitchActive;
    }

    public synchronized void setKillSwitchActive(boolean killSwitchActive) {
        this.killSwitchActive = killSwitchActive;
    }

    public synchronized void triggerEmergencyStop() {
        this.killSwitchActive = true;
        this.shadowModeEnabled = false;
    }

    public NativeMLInferenceAdapter getAdapter() {
        return adapter;
    }

    public ShadowMetrics getMetrics() {
        return metrics;
    }

    public List<ShadowInferenceEvent> getEventHistory() {
        return Collections.unmodifiableList(new ArrayList<>(eventBuffer));
    }

    public ShadowInferenceEvent getEventForTransaction(String transactionId) {
        if (transactionId == null) return null;
        return transactionEventIndex.get(transactionId);
    }

    /**
     * Executes shadow evaluation synchronously with strict error containment.
     * Guaranteed to never throw any unhandled exception or modify liveResult.
     */
    public ShadowInferenceEvent executeShadowEvaluation(Transaction tx, UserProfile profile,
                                                        int rollingVelocity, DetectionResult liveResult) {
        return executeShadowEvaluation(tx, profile, rollingVelocity, liveResult, null);
    }

    /**
     * Overloaded shadow evaluation supporting precomputed responses to eliminate duplicate inference requests.
     */
    public ShadowInferenceEvent executeShadowEvaluation(Transaction tx, UserProfile profile,
                                                        int rollingVelocity, DetectionResult liveResult,
                                                        NativeInferenceResponse precomputedResponse) {
        metrics.recordRequest();
        long startNs = System.nanoTime();

        String txId = (tx != null && tx.getTransactionId() != null) ? tx.getTransactionId() : "TX-UNKNOWN";
        String liveVerdict = (liveResult != null && liveResult.getVerdict() != null) ? liveResult.getVerdict().name() : "UNRECORDED";
        int liveScore = (liveResult != null) ? liveResult.getRiskScore() : -1;
        String liveThreat = (liveResult != null && liveResult.getDominantThreat() != null) ? liveResult.getDominantThreat() : "None";

        try {
            // 1. Kill Switch Check
            if (killSwitchActive) {
                metrics.recordKillSwitchTriggered();
                double latency = (System.nanoTime() - startNs) / 1_000_000.0;
                ShadowInferenceEvent event = new ShadowInferenceEvent(
                        UUID.randomUUID().toString(),
                        System.currentTimeMillis(),
                        NativeInferenceContract.CONTRACT_VERSION,
                        NativeInferenceContract.SCHEMA_VERSION,
                        txId,
                        "none",
                        "none",
                        InferenceStatus.DISABLED,
                        null,
                        null,
                        latency,
                        "ERR_KILL_SWITCH_ACTIVE",
                        "Shadow execution halted by emergency kill switch",
                        liveVerdict,
                        liveScore,
                        liveThreat
                );
                recordEvent(event);
                return event;
            }

            // 2. Disabled-by-Default Check
            if (!shadowModeEnabled) {
                metrics.recordDisabledOrSkipped();
                double latency = (System.nanoTime() - startNs) / 1_000_000.0;
                ShadowInferenceEvent event = new ShadowInferenceEvent(
                        UUID.randomUUID().toString(),
                        System.currentTimeMillis(),
                        NativeInferenceContract.CONTRACT_VERSION,
                        NativeInferenceContract.SCHEMA_VERSION,
                        txId,
                        "none",
                        "none",
                        InferenceStatus.DISABLED,
                        null,
                        null,
                        latency,
                        "ERR_SHADOW_MODE_DISABLED",
                        "Shadow mode is inactive by default",
                        liveVerdict,
                        liveScore,
                        liveThreat
                );
                recordEvent(event);
                return event;
            }

            // 3. Transaction validation
            if (tx == null) {
                metrics.recordInvalidResponse();
                double latency = (System.nanoTime() - startNs) / 1_000_000.0;
                ShadowInferenceEvent event = new ShadowInferenceEvent(
                        UUID.randomUUID().toString(),
                        System.currentTimeMillis(),
                        NativeInferenceContract.CONTRACT_VERSION,
                        NativeInferenceContract.SCHEMA_VERSION,
                        txId,
                        "none",
                        "none",
                        InferenceStatus.INVALID_INPUT,
                        null,
                        null,
                        latency,
                        NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
                        "Transaction payload cannot be null",
                        liveVerdict,
                        liveScore,
                        liveThreat
                );
                recordEvent(event);
                return event;
            }

            // 4. Feature Extraction (Deterministic & Leak-Free)
            float[] features = NativeFeatureExtractor.extractFeatures(tx, profile, rollingVelocity);
            NativeInferenceRequest request = new NativeInferenceRequest(
                    NativeInferenceContract.CONTRACT_VERSION,
                    UUID.randomUUID().toString(),
                    txId,
                    tx.getTimestamp(),
                    NativeInferenceContract.SCHEMA_VERSION,
                    features
            );

            // 5. Predict via Adapter (reusing precomputedResponse if provided to eliminate duplicate requests)
            NativeInferenceResponse response = (precomputedResponse != null) ? precomputedResponse
                    : (adapter != null ? adapter.predict(request) : null);
            double totalLatency = (System.nanoTime() - startNs) / 1_000_000.0;

            // 6. Record Metrics based on status
            if (response == null) {
                metrics.recordBackendError();
                ShadowInferenceEvent event = new ShadowInferenceEvent(
                        UUID.randomUUID().toString(),
                        System.currentTimeMillis(),
                        NativeInferenceContract.CONTRACT_VERSION,
                        NativeInferenceContract.SCHEMA_VERSION,
                        txId,
                        "none",
                        "none",
                        InferenceStatus.INFERENCE_ERROR,
                        null,
                        null,
                        totalLatency,
                        NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                        "Adapter produced null response",
                        liveVerdict,
                        liveScore,
                        liveThreat
                );
                recordEvent(event);
                return event;
            }

            InferenceStatus status = response.getStatus();
            switch (status) {
                case SUCCESS:
                    metrics.recordSuccess();
                    break;
                case MODEL_UNAVAILABLE:
                    metrics.recordModelUnavailable();
                    break;
                case INVALID_INPUT:
                case INCOMPATIBLE_VERSION:
                    metrics.recordInvalidResponse();
                    break;
                case TIMEOUT:
                    metrics.recordTimeout();
                    break;
                case DISABLED:
                    metrics.recordDisabledOrSkipped();
                    break;
                case INFERENCE_ERROR:
                default:
                    metrics.recordBackendError();
                    break;
            }

            // 7. Build Shadow Inference Event
            ShadowInferenceEvent event = new ShadowInferenceEvent(
                    response.getRequestId(),
                    System.currentTimeMillis(),
                    response.getContractVersion(),
                    NativeInferenceContract.SCHEMA_VERSION,
                    txId,
                    response.getModelId(),
                    response.getModelVersion(),
                    status,
                    response.getFraudRiskScore(),
                    response.getCalibratedProbability(),
                    response.getLatencyMs(),
                    response.getErrorCode(),
                    response.getErrorMessage(),
                    liveVerdict,
                    liveScore,
                    liveThreat
            );

            recordEvent(event);
            return event;

        } catch (Throwable t) {
            // Absolute safety containment: live execution path is 100% immune
            metrics.recordBackendError();
            double latency = (System.nanoTime() - startNs) / 1_000_000.0;
            ShadowInferenceEvent fallback = new ShadowInferenceEvent(
                    UUID.randomUUID().toString(),
                    System.currentTimeMillis(),
                    NativeInferenceContract.CONTRACT_VERSION,
                    NativeInferenceContract.SCHEMA_VERSION,
                    txId,
                    "none",
                    "none",
                    InferenceStatus.INFERENCE_ERROR,
                    null,
                    null,
                    latency,
                    NativeInferenceContract.ERR_INFERENCE_FAILED,
                    "Unhandled exception in shadow coordinator: " + t.getMessage(),
                    liveVerdict,
                    liveScore,
                    liveThreat
            );
            recordEvent(fallback);
            return fallback;
        }
    }

    /**
     * Submits shadow evaluation asynchronously (fire-and-forget) to guarantee zero impact on live thread.
     */
    public Future<ShadowInferenceEvent> submitShadowEvaluationAsync(Transaction tx, UserProfile profile,
                                                                   int rollingVelocity, DetectionResult liveResult) {
        return asyncExecutor.submit(() -> executeShadowEvaluation(tx, profile, rollingVelocity, liveResult, null));
    }

    public Future<ShadowInferenceEvent> submitShadowEvaluationAsync(Transaction tx, UserProfile profile,
                                                                   int rollingVelocity, DetectionResult liveResult,
                                                                   NativeInferenceResponse precomputedResponse) {
        return asyncExecutor.submit(() -> executeShadowEvaluation(tx, profile, rollingVelocity, liveResult, precomputedResponse));
    }

    private synchronized void recordEvent(ShadowInferenceEvent event) {
        if (event == null) return;

        // Bounded capacity eviction
        while (eventBuffer.size() >= MAX_EVENT_BUFFER_SIZE) {
            ShadowInferenceEvent evicted = eventBuffer.pollFirst();
            if (evicted != null && evicted.getTransactionId() != null) {
                // If the evicted event is still the indexed one, remove it
                transactionEventIndex.remove(evicted.getTransactionId(), evicted);
            }
        }

        eventBuffer.addLast(event);
        transactionEventIndex.put(event.getTransactionId(), event);
    }
}
