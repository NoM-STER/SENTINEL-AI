package com.sentinel.test;

import com.sentinel.ml.*;
import com.sentinel.model.*;
import com.sentinel.model.detectors.CompositeEnsembleDetector;

import java.util.UUID;

/**
 * Synthetic Contract and Safety Verification Suite for Native ML Inference Adapter.
 *
 * Verifies all 10 core integration safeguards:
 * 1. Valid request/response round trips.
 * 2. Contract version compatibility.
 * 3. Feature-order and schema validation.
 * 4. Missing and non-finite input rejection (NaN, Inf, range bounds).
 * 5. Model-unavailable behavior.
 * 6. Timeout and exception handling.
 * 7. Invalid model output rejection.
 * 8. Request/response correlation.
 * 9. Adapter remains inactive by default.
 * 10. Existing Java decision behavior remains unchanged.
 */
public class NativeMLInferenceContractTest {

    private static int testsRun = 0;
    private static int testsPassed = 0;

    public static void main(String[] args) {
        System.out.println("=================================================================");
        System.out.println("   SENTINEL AI - Native ML Inference Contract & Safety Tests");
        System.out.println("=================================================================");

        test1_ValidRoundTrip();
        test2_ContractVersionCompatibility();
        test3_FeatureOrderAndSchemaValidation();
        test4_MissingAndNonFiniteInputRejection();
        test5_ModelUnavailableBehavior();
        test6_TimeoutAndExceptionHandling();
        test7_InvalidModelOutputRejection();
        test8_RequestResponseCorrelation();
        test9_AdapterInactiveByDefault();
        test10_ExistingDecisionBehaviorUnchanged();

        System.out.println("=================================================================");
        System.out.printf("   TEST SUMMARY: %d/%d PASSED\n", testsPassed, testsRun);
        System.out.println("=================================================================");

        if (testsPassed != testsRun) {
            System.err.println("FAILED: Some contract tests did not pass!");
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

    private static float[] createValidFeatureVector() {
        return new float[]{
                149.99f, // amount: valid [0.01, 1000000.0]
                0.85f,   // amount_zscore: valid [-5.0, 50.0]
                2.0f,    // tx_velocity_60s: valid [1.0, 1000.0]
                0.0f,    // is_vpn_tor: {0.0, 1.0}
                1.0f,    // device_trust_match: {-1.0, 0.0, 1.0}
                0.0f,    // impossible_travel_flag: {0.0, 1.0}
                1.0f,    // card_network_code: {0.0, 1.0, 2.0, 3.0, 4.0} (Visa)
                14.0f,   // utc_hour_of_day: valid [0.0, 23.0]
                3.0f     // utc_day_of_week: valid [1.0, 7.0] (Wednesday)
        };
    }

    /**
     * Test 1: Valid request/response round trip.
     */
    private static void test1_ValidRoundTrip() {
        MockNativeMLBackend backend = new MockNativeMLBackend("sentinel-test-model", "1.0.0");
        backend.setFixedRiskScore(0.35);
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 100);
        adapter.setEnabled(true);

        NativeInferenceRequest request = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-001",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                createValidFeatureVector()
        );

        NativeInferenceResponse response = adapter.predict(request);

        boolean pass = response != null
                && response.getStatus() == InferenceStatus.SUCCESS
                && response.isSuccessful()
                && response.getFraudRiskScore() != null
                && Math.abs(response.getFraudRiskScore() - 0.35) < 1e-4
                && request.getRequestId().equals(response.getRequestId())
                && response.getErrorCode() == null;

        assertTrue("Test 1: Valid Request/Response Round Trip", pass,
                "Expected SUCCESS with score 0.35, got: " + (response != null ? response.getStatus() : "null"));
    }

    /**
     * Test 2: Contract version compatibility.
     */
    private static void test2_ContractVersionCompatibility() {
        MockNativeMLBackend backend = new MockNativeMLBackend();
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 100);
        adapter.setEnabled(true);

        NativeInferenceRequest badRequest = new NativeInferenceRequest(
                "99.0.0", // Unsupported contract version
                UUID.randomUUID().toString(),
                "TX-TEST-002",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                createValidFeatureVector()
        );

        NativeInferenceResponse response = adapter.predict(badRequest);

        boolean pass = response != null
                && response.getStatus() == InferenceStatus.INCOMPATIBLE_VERSION
                && response.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_CONTRACT_VERSION_MISMATCH.equals(response.getErrorCode());

        assertTrue("Test 2: Contract Version Compatibility", pass,
                "Expected INCOMPATIBLE_VERSION with null score, got: " + (response != null ? response.getStatus() : "null"));
    }

    /**
     * Test 3: Feature-order and schema validation.
     */
    private static void test3_FeatureOrderAndSchemaValidation() {
        MockNativeMLBackend backend = new MockNativeMLBackend();
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 100);
        adapter.setEnabled(true);

        // 3a. Incompatible schema version
        NativeInferenceRequest badSchema = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-003A",
                System.currentTimeMillis(),
                "schema-v999",
                createValidFeatureVector()
        );
        NativeInferenceResponse resp3a = adapter.predict(badSchema);

        // 3b. Invalid feature count (e.g. 8 features instead of 9)
        float[] shortVector = new float[]{100.0f, 0.0f, 1.0f, 0.0f, 1.0f, 0.0f, 1.0f, 12.0f};
        NativeInferenceRequest badCount = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-003B",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                shortVector
        );
        NativeInferenceResponse resp3b = adapter.predict(badCount);

        boolean pass = resp3a.getStatus() == InferenceStatus.INCOMPATIBLE_VERSION
                && resp3a.getFraudRiskScore() == null
                && resp3b.getStatus() == InferenceStatus.INVALID_INPUT
                && resp3b.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_INVALID_FEATURE_COUNT.equals(resp3b.getErrorCode());

        assertTrue("Test 3: Feature-Order and Schema Validation", pass,
                "Failed schema or feature count checks");
    }

    /**
     * Test 4: Missing and non-finite input rejection (NaN, Inf, range bounds).
     */
    private static void test4_MissingAndNonFiniteInputRejection() {
        MockNativeMLBackend backend = new MockNativeMLBackend();
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 100);
        adapter.setEnabled(true);

        // 4a. NaN in amount
        float[] nanVector = createValidFeatureVector();
        nanVector[0] = Float.NaN;
        NativeInferenceRequest nanReq = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-004A",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                nanVector
        );
        NativeInferenceResponse nanResp = adapter.predict(nanReq);

        // 4b. Infinity in z-score
        float[] infVector = createValidFeatureVector();
        infVector[1] = Float.POSITIVE_INFINITY;
        NativeInferenceRequest infReq = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-004B",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                infVector
        );
        NativeInferenceResponse infResp = adapter.predict(infReq);

        // 4c. Non-positive amount
        float[] negAmountVector = createValidFeatureVector();
        negAmountVector[0] = -50.0f;
        NativeInferenceRequest negReq = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-004C",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                negAmountVector
        );
        NativeInferenceResponse negResp = adapter.predict(negReq);

        // 4d. Out-of-bounds discrete feature
        float[] badDiscreteVector = createValidFeatureVector();
        badDiscreteVector[4] = 99.0f; // device_trust_match must be {-1.0, 0.0, 1.0}
        NativeInferenceRequest discReq = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-004D",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                badDiscreteVector
        );
        NativeInferenceResponse discResp = adapter.predict(discReq);

        boolean pass = nanResp.getStatus() == InferenceStatus.INVALID_INPUT
                && nanResp.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_NON_FINITE_INPUT.equals(nanResp.getErrorCode())
                && infResp.getStatus() == InferenceStatus.INVALID_INPUT
                && infResp.getFraudRiskScore() == null
                && negResp.getStatus() == InferenceStatus.INVALID_INPUT
                && negResp.getFraudRiskScore() == null
                && discResp.getStatus() == InferenceStatus.INVALID_INPUT
                && discResp.getFraudRiskScore() == null;

        assertTrue("Test 4: Missing and Non-Finite Input Rejection", pass,
                "Failed non-finite or range rejection");
    }

    /**
     * Test 5: Model-unavailable behavior.
     */
    private static void test5_ModelUnavailableBehavior() {
        // 5a. Null backend
        NativeMLInferenceAdapter adapterNullBackend = new NativeMLInferenceAdapter(null, 100);
        adapterNullBackend.setEnabled(true);

        NativeInferenceRequest req = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-005A",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                createValidFeatureVector()
        );
        NativeInferenceResponse resp5a = adapterNullBackend.predict(req);

        // 5b. Backend reporting isAvailable() == false
        MockNativeMLBackend unavailableBackend = new MockNativeMLBackend();
        unavailableBackend.setAvailable(false);
        NativeMLInferenceAdapter adapterUnavail = new NativeMLInferenceAdapter(unavailableBackend, 100);
        adapterUnavail.setEnabled(true);
        NativeInferenceResponse resp5b = adapterUnavail.predict(req);

        boolean pass = resp5a.getStatus() == InferenceStatus.MODEL_UNAVAILABLE
                && resp5a.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_MODEL_UNAVAILABLE.equals(resp5a.getErrorCode())
                && resp5b.getStatus() == InferenceStatus.MODEL_UNAVAILABLE
                && resp5b.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_MODEL_UNAVAILABLE.equals(resp5b.getErrorCode());

        assertTrue("Test 5: Model-Unavailable Behavior", pass,
                "Expected MODEL_UNAVAILABLE with null score");
    }

    /**
     * Test 6: Timeout and exception handling.
     */
    private static void test6_TimeoutAndExceptionHandling() {
        // 6a. Timeout test: backend takes 100ms, adapter timeout is 20ms
        MockNativeMLBackend slowBackend = new MockNativeMLBackend();
        slowBackend.setSimulatedDelayMs(100);
        NativeMLInferenceAdapter timeoutAdapter = new NativeMLInferenceAdapter(slowBackend, 20);
        timeoutAdapter.setEnabled(true);

        NativeInferenceRequest req = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-006A",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                createValidFeatureVector()
        );
        NativeInferenceResponse timeoutResp = timeoutAdapter.predict(req);

        // 6b. Internal exception test
        MockNativeMLBackend faultyBackend = new MockNativeMLBackend();
        faultyBackend.setThrowException(true);
        NativeMLInferenceAdapter faultyAdapter = new NativeMLInferenceAdapter(faultyBackend, 100);
        faultyAdapter.setEnabled(true);
        NativeInferenceResponse faultResp = faultyAdapter.predict(req);

        boolean pass = timeoutResp.getStatus() == InferenceStatus.TIMEOUT
                && timeoutResp.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_TIMEOUT.equals(timeoutResp.getErrorCode())
                && faultResp.getStatus() == InferenceStatus.INFERENCE_ERROR
                && faultResp.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_INFERENCE_FAILED.equals(faultResp.getErrorCode());

        assertTrue("Test 6: Timeout and Exception Handling", pass,
                "Failed timeout or exception handling");
    }

    /**
     * Test 7: Invalid model output rejection.
     */
    private static void test7_InvalidModelOutputRejection() {
        MockNativeMLBackend corruptBackend = new MockNativeMLBackend();
        corruptBackend.setProduceInvalidOutput(true); // Produces NaN score
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(corruptBackend, 100);
        adapter.setEnabled(true);

        NativeInferenceRequest req = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-007",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                createValidFeatureVector()
        );

        NativeInferenceResponse response = adapter.predict(req);

        boolean pass = response != null
                && response.getStatus() == InferenceStatus.INFERENCE_ERROR
                && response.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT.equals(response.getErrorCode());

        assertTrue("Test 7: Invalid Model Output Rejection", pass,
                "Failed invalid output rejection; got score: " + (response != null ? response.getFraudRiskScore() : "null"));
    }

    /**
     * Test 8: Request/response correlation.
     */
    private static void test8_RequestResponseCorrelation() {
        MockNativeMLBackend backend = new MockNativeMLBackend();
        NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 100);
        adapter.setEnabled(true);

        String explicitRequestId = "REQ-CORRELATION-" + UUID.randomUUID();
        NativeInferenceRequest req = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                explicitRequestId,
                "TX-TEST-008",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                createValidFeatureVector()
        );

        NativeInferenceResponse response = adapter.predict(req);

        boolean pass = response != null
                && explicitRequestId.equals(response.getRequestId());

        assertTrue("Test 8: Request/Response Correlation", pass,
                "Correlation ID did not match: " + (response != null ? response.getRequestId() : "null"));
    }

    /**
     * Test 9: Adapter remains inactive by default.
     */
    private static void test9_AdapterInactiveByDefault() {
        MockNativeMLBackend backend = new MockNativeMLBackend();
        // New adapter instantiated with default settings
        NativeMLInferenceAdapter defaultAdapter = new NativeMLInferenceAdapter(backend);

        boolean initialEnabledState = defaultAdapter.isEnabled();

        NativeInferenceRequest req = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-TEST-009",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                createValidFeatureVector()
        );

        NativeInferenceResponse response = defaultAdapter.predict(req);

        boolean pass = !initialEnabledState
                && response != null
                && response.getStatus() == InferenceStatus.DISABLED
                && response.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_ADAPTER_DISABLED.equals(response.getErrorCode());

        assertTrue("Test 9: Adapter Inactive by Default", pass,
                "Adapter was not disabled by default or produced a non-null score");
    }

    /**
     * Test 10: Existing Java decision behavior remains unchanged.
     */
    private static void test10_ExistingDecisionBehaviorUnchanged() {
        try {
            // Instantiate standard CompositeEnsembleDetector
            CompositeEnsembleDetector ensemble = new CompositeEnsembleDetector();

            // Verify standard detector set is untouched: 4 default rule detectors
            int detectorCount = ensemble.getDetectors().size();

            // Create test transaction
            Transaction tx = new Transaction(
                    "TX-REGRESSION-10",
                    "USR_REG_10",
                    "Regression Tester",
                    "Visa •• 4321",
                    120.00,
                    "USD",
                    System.currentTimeMillis(),
                    "192.168.1.100",
                    "New York, USA",
                    "DEV_HASH_REG_10",
                    false
            );

            UserProfile profile = new UserProfile(
                    "USR_REG_10",
                    "Regression Tester",
                    "New York, USA",
                    "DEV_HASH_REG_10",
                    100.0,
                    15.0,
                    10,
                    0,
                    false
            );

            DetectionResult result = ensemble.analyze(tx, profile);

            // Assert baseline behavior is preserved
            boolean pass = detectorCount == 4
                    && result != null
                    && result.getRiskScore() < 55 // Clean profile should be low risk / APPROVED
                    && result.getVerdict() == DetectionResult.Verdict.APPROVED;

            assertTrue("Test 10: Existing Java Decision Behavior Unchanged", pass,
                    "Existing ensemble altered: detectors=" + detectorCount + ", verdict=" + (result != null ? result.getVerdict() : "null"));

        } catch (Exception e) {
            assertTrue("Test 10: Existing Java Decision Behavior Unchanged", false,
                    "Exception during ensemble analysis: " + e.getMessage());
        }
    }
}
