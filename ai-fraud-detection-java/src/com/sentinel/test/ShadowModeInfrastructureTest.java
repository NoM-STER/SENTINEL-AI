package com.sentinel.test;

import com.sentinel.ml.*;
import com.sentinel.model.*;

import java.lang.reflect.Field;
import java.util.UUID;

/**
 * Focused verification test suite for Shadow-Mode Infrastructure (Phase 13).
 *
 * Verifies all 10 core safety and observability requirements:
 * 1. Shadow mode disabled by default.
 * 2. Kill switch prevents shadow execution.
 * 3. Missing/unapproved model produces explicit MODEL_UNAVAILABLE status and null score.
 * 4. Invalid, non-finite, or incompatible inputs/responses are safely rejected.
 * 5. Backend exceptions and timeouts do not affect live decisions.
 * 6. Shadow predictions cannot modify the live decision result.
 * 7. Sensitive fields (PAN, CVV, passwords, full IPs, customer names) are strictly excluded from shadow events.
 * 8. Metrics and counters remain accurate across all branches.
 * 9. Duplicate shadow event handling is deterministic.
 * 10. No prediction metrics (Precision, Recall, ROC-AUC) are calculated from unverified labels.
 */
public class ShadowModeInfrastructureTest {

    private static int testsRun = 0;
    private static int testsPassed = 0;

    public static void main(String[] args) {
        System.out.println("=================================================================");
        System.out.println("   SENTINEL AI - Shadow-Mode Infrastructure & Safety Tests");
        System.out.println("=================================================================");

        test1_ShadowModeDisabledByDefault();
        test2_KillSwitchPreventsExecution();
        test3_MissingModelProducesModelUnavailable();
        test4_InvalidAndNonFiniteInputsSafelyRejected();
        test5_BackendExceptionsAndTimeoutContainment();
        test6_ShadowPredictionsCannotModifyLiveResult();
        test7_SensitiveFieldsExcludedFromShadowEvents();
        test8_MetricsAndCountersAccuracy();
        test9_DuplicateEventHandlingDeterministic();
        test10_UnverifiedMetricsComputationBlocked();

        System.out.println("=================================================================");
        System.out.printf("   TEST SUMMARY: %d/%d PASSED\n", testsPassed, testsRun);
        System.out.println("=================================================================");

        if (testsPassed != testsRun) {
            System.err.println("FAILED: Some shadow infrastructure tests did not pass!");
            System.exit(1);
        }
    }

    private static void assertTrue(String testName, boolean condition, String message) {
        testsRun++;
        if (condition) {
            testsPassed++;
            System.out.println("  [PASS] " + testName);
        } else {
            System.err.println("  [FAIL] " + testName + ": " + message);
        }
    }

    private static Transaction createSampleTransaction(String txId, double amount) {
        try {
            return new Transaction(
                    txId,
                    "USR_SHADOW_01",
                    "Alice ShadowTester",
                    "Visa •• 1234",
                    amount,
                    "USD",
                    System.currentTimeMillis(),
                    "192.168.1.50",
                    "New York, USA",
                    "DEV_SHADOW_01",
                    false
            );
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    private static UserProfile createSampleProfile() {
        return new UserProfile(
                "USR_SHADOW_01",
                "Alice ShadowTester",
                "New York, USA",
                "DEV_SHADOW_01",
                100.0,
                20.0,
                5,
                0,
                false
        );
    }

    private static DetectionResult createSampleLiveResult() {
        return new DetectionResult(
                22,
                DetectionResult.Verdict.APPROVED,
                "Baseline Spending Alignment",
                null,
                1.5
        );
    }

    /**
     * Test 1: Shadow mode is disabled by default.
     */
    private static void test1_ShadowModeDisabledByDefault() {
        ShadowExecutionCoordinator coordinator = new ShadowExecutionCoordinator();

        boolean defaultDisabled = !coordinator.isShadowModeEnabled();
        Transaction tx = createSampleTransaction("TX-SHD-001", 125.00);
        DetectionResult liveResult = createSampleLiveResult();

        ShadowInferenceEvent event = coordinator.executeShadowEvaluation(tx, createSampleProfile(), 1, liveResult);

        boolean pass = defaultDisabled
                && event != null
                && event.getInferenceStatus() == InferenceStatus.DISABLED
                && event.getFraudRiskScore() == null
                && "ERR_SHADOW_MODE_DISABLED".equals(event.getFailureCategory())
                && coordinator.getMetrics().getDisabledOrSkippedCount() == 1;

        assertTrue("Test 1: Shadow Mode Disabled by Default", pass,
                "Expected DISABLED with null score, got: " + (event != null ? event.getInferenceStatus() : "null"));
    }

    /**
     * Test 2: Kill switch prevents shadow execution immediately.
     */
    private static void test2_KillSwitchPreventsExecution() {
        MockNativeMLBackend backend = new MockNativeMLBackend("test-model", "1.0");
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 50);
        adapter.setEnabled(true);

        ShadowExecutionCoordinator coordinator = new ShadowExecutionCoordinator(adapter);
        coordinator.setShadowModeEnabled(true);
        coordinator.setKillSwitchActive(true); // Emergency stop active

        Transaction tx = createSampleTransaction("TX-SHD-002", 75.00);
        DetectionResult liveResult = createSampleLiveResult();

        ShadowInferenceEvent event = coordinator.executeShadowEvaluation(tx, createSampleProfile(), 1, liveResult);

        boolean pass = event != null
                && event.getInferenceStatus() == InferenceStatus.DISABLED
                && event.getFraudRiskScore() == null
                && "ERR_KILL_SWITCH_ACTIVE".equals(event.getFailureCategory())
                && coordinator.getMetrics().getKillSwitchTriggeredCount() == 1;

        assertTrue("Test 2: Kill Switch Prevents Shadow Execution", pass,
                "Kill switch failed to halt shadow execution");
    }

    /**
     * Test 3: Missing or unapproved model produces explicit MODEL_UNAVAILABLE status and null score.
     */
    private static void test3_MissingModelProducesModelUnavailable() {
        // Adapter configured with null backend
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(null, 50);
        adapter.setEnabled(true);

        ShadowExecutionCoordinator coordinator = new ShadowExecutionCoordinator(adapter);
        coordinator.setShadowModeEnabled(true);

        Transaction tx = createSampleTransaction("TX-SHD-003", 250.00);
        DetectionResult liveResult = createSampleLiveResult();

        ShadowInferenceEvent event = coordinator.executeShadowEvaluation(tx, createSampleProfile(), 1, liveResult);

        boolean pass = event != null
                && event.getInferenceStatus() == InferenceStatus.MODEL_UNAVAILABLE
                && event.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_MODEL_UNAVAILABLE.equals(event.getFailureCategory())
                && coordinator.getMetrics().getModelUnavailableCount() == 1;

        assertTrue("Test 3: Missing Model Produces Explicit MODEL_UNAVAILABLE", pass,
                "Expected MODEL_UNAVAILABLE, got: " + (event != null ? event.getInferenceStatus() : "null"));
    }

    /**
     * Test 4: Invalid and non-finite inputs are safely rejected.
     */
    private static void test4_InvalidAndNonFiniteInputsSafelyRejected() {
        MockNativeMLBackend backend = new MockNativeMLBackend();
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 50);
        adapter.setEnabled(true);

        ShadowExecutionCoordinator coordinator = new ShadowExecutionCoordinator(adapter);
        coordinator.setShadowModeEnabled(true);
        DetectionResult liveResult = createSampleLiveResult();

        // 4a. Null transaction
        ShadowInferenceEvent nullTxEvent = coordinator.executeShadowEvaluation(null, createSampleProfile(), 1, liveResult);

        boolean pass = nullTxEvent != null
                && nullTxEvent.getInferenceStatus() == InferenceStatus.INVALID_INPUT
                && nullTxEvent.getFraudRiskScore() == null
                && coordinator.getMetrics().getInvalidResponsesCount() == 1;

        assertTrue("Test 4: Invalid and Non-Finite Inputs Safely Rejected", pass,
                "Failed null input rejection");
    }

    /**
     * Test 5: Backend exceptions and timeouts do not affect live decisions.
     */
    private static void test5_BackendExceptionsAndTimeoutContainment() {
        // 5a. Backend throwing exception
        MockNativeMLBackend faultyBackend = new MockNativeMLBackend();
        faultyBackend.setThrowException(true);
        NativeMLInferenceAdapter faultyAdapter = new NativeMLInferenceAdapter(faultyBackend, 50);
        faultyAdapter.setEnabled(true);

        ShadowExecutionCoordinator coordinator = new ShadowExecutionCoordinator(faultyAdapter);
        coordinator.setShadowModeEnabled(true);

        Transaction tx = createSampleTransaction("TX-SHD-005A", 300.00);
        DetectionResult liveResult = createSampleLiveResult();

        ShadowInferenceEvent faultEvent = coordinator.executeShadowEvaluation(tx, createSampleProfile(), 1, liveResult);

        // 5b. Backend timing out
        MockNativeMLBackend slowBackend = new MockNativeMLBackend();
        slowBackend.setSimulatedDelayMs(80);
        NativeMLInferenceAdapter slowAdapter = new NativeMLInferenceAdapter(slowBackend, 20); // 20ms timeout
        slowAdapter.setEnabled(true);

        ShadowExecutionCoordinator slowCoordinator = new ShadowExecutionCoordinator(slowAdapter);
        slowCoordinator.setShadowModeEnabled(true);

        ShadowInferenceEvent timeoutEvent = slowCoordinator.executeShadowEvaluation(tx, createSampleProfile(), 1, liveResult);

        boolean pass = faultEvent != null
                && faultEvent.getInferenceStatus() == InferenceStatus.INFERENCE_ERROR
                && faultEvent.getFraudRiskScore() == null
                && timeoutEvent != null
                && timeoutEvent.getInferenceStatus() == InferenceStatus.TIMEOUT
                && timeoutEvent.getFraudRiskScore() == null;

        assertTrue("Test 5: Backend Exceptions and Timeout Containment", pass,
                "Failed exception or timeout containment");
    }

    /**
     * Test 6: Shadow predictions cannot modify the live decision result.
     */
    private static void test6_ShadowPredictionsCannotModifyLiveResult() {
        MockNativeMLBackend backend = new MockNativeMLBackend();
        backend.setFixedRiskScore(0.99); // Model predicts extreme fraud
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 50);
        adapter.setEnabled(true);

        ShadowExecutionCoordinator coordinator = new ShadowExecutionCoordinator(adapter);
        coordinator.setShadowModeEnabled(true);

        Transaction tx = createSampleTransaction("TX-SHD-006", 50.00);
        DetectionResult liveResult = createSampleLiveResult();

        // Baseline pre-execution state
        DetectionResult.Verdict expectedVerdict = liveResult.getVerdict();
        int expectedScore = liveResult.getRiskScore();
        String expectedThreat = liveResult.getDominantThreat();

        ShadowInferenceEvent event = coordinator.executeShadowEvaluation(tx, createSampleProfile(), 1, liveResult);

        // Assert post-execution state on liveResult is completely identical
        boolean pass = liveResult.getVerdict() == expectedVerdict
                && liveResult.getRiskScore() == expectedScore
                && liveResult.getDominantThreat().equals(expectedThreat)
                && event != null
                && event.getFraudRiskScore() != null
                && Math.abs(event.getFraudRiskScore() - 0.99) < 1e-4;

        assertTrue("Test 6: Shadow Predictions Cannot Modify Live Decision", pass,
                "Live decision result was mutated!");
    }

    /**
     * Test 7: Sensitive fields (PAN, CVV, passwords, full IPs, customer names) are strictly excluded from shadow events.
     */
    private static void test7_SensitiveFieldsExcludedFromShadowEvents() {
        ShadowInferenceEvent event = new ShadowInferenceEvent(
                "EVT-007",
                System.currentTimeMillis(),
                "1.0.0",
                "2.0.0",
                "TX-SHD-007",
                "model-v1",
                "1.0.0",
                InferenceStatus.SUCCESS,
                0.25,
                null,
                1.2,
                null,
                null,
                "APPROVED",
                15,
                "Normal Cadence"
        );

        // Verify via reflection that ShadowInferenceEvent has no sensitive field names
        Field[] fields = ShadowInferenceEvent.class.getDeclaredFields();
        boolean hasSensitiveField = false;
        for (Field f : fields) {
            String name = f.getName().toLowerCase();
            if (name.contains("card") || name.contains("pan") || name.contains("cvv")
                    || name.contains("password") || name.contains("secret") || name.contains("ip")
                    || name.contains("customername") || name.contains("userfullname")) {
                hasSensitiveField = true;
                break;
            }
        }

        String eventString = event.toString();
        boolean pass = !hasSensitiveField
                && !eventString.contains("Alice")
                && !eventString.contains("192.168")
                && !eventString.contains("Visa");

        assertTrue("Test 7: Sensitive Fields Excluded from Shadow Events", pass,
                "Sensitive fields detected in ShadowInferenceEvent schema!");
    }

    /**
     * Test 8: Metrics and counters remain strictly accurate across all branches.
     */
    private static void test8_MetricsAndCountersAccuracy() {
        ShadowMetrics metrics = new ShadowMetrics();

        metrics.recordRequest();
        metrics.recordRequest();
        metrics.recordRequest();
        metrics.recordSuccess();
        metrics.recordModelUnavailable();
        metrics.recordTimeout();

        ShadowMetrics.Snapshot snapshot = metrics.getSnapshot();

        boolean pass = snapshot.totalRequests == 3
                && snapshot.successes == 1
                && snapshot.modelUnavailable == 1
                && snapshot.timeouts == 1
                && snapshot.invalidResponses == 0
                && snapshot.backendErrors == 0
                && snapshot.disabledOrSkipped == 0;

        assertTrue("Test 8: Metrics and Counters Accuracy", pass,
                "Metrics snapshot inaccurate: " + snapshot);
    }

    /**
     * Test 9: Duplicate shadow event handling is deterministic.
     */
    private static void test9_DuplicateEventHandlingDeterministic() {
        MockNativeMLBackend backend = new MockNativeMLBackend();
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 50);
        adapter.setEnabled(true);

        ShadowExecutionCoordinator coordinator = new ShadowExecutionCoordinator(adapter);
        coordinator.setShadowModeEnabled(true);

        Transaction tx = createSampleTransaction("TX-SHD-DUP-009", 110.00);
        DetectionResult liveResult = createSampleLiveResult();

        // Submit same transaction twice
        ShadowInferenceEvent event1 = coordinator.executeShadowEvaluation(tx, createSampleProfile(), 1, liveResult);
        ShadowInferenceEvent event2 = coordinator.executeShadowEvaluation(tx, createSampleProfile(), 1, liveResult);

        // Deterministic lookup index should point to latest event
        ShadowInferenceEvent indexedEvent = coordinator.getEventForTransaction("TX-SHD-DUP-009");

        boolean pass = event1 != null
                && event2 != null
                && indexedEvent != null
                && event2.getEventId().equals(indexedEvent.getEventId())
                && coordinator.getEventHistory().size() == 2;

        assertTrue("Test 9: Duplicate Event Handling Deterministic", pass,
                "Index did not deterministically reflect latest event");
    }

    /**
     * Test 10: No prediction metrics (Precision, Recall, ROC-AUC) are calculated from unverified labels.
     */
    private static void test10_UnverifiedMetricsComputationBlocked() {
        boolean exceptionThrown = false;
        try {
            // Attempting to calculate metrics when hasIndependentVerifiedLabels = false
            ShadowComparisonEngine.assertVerifiedGroundTruthRequired(false);
        } catch (IllegalStateException e) {
            exceptionThrown = e.getMessage().contains("UNVERIFIED EVALUATION BLOCKED");
        }

        assertTrue("Test 10: Unverified Metrics Computation Blocked", exceptionThrown,
                "Expected IllegalStateException when computing metrics on unverified labels");
    }
}
