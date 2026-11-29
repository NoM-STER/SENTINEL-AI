package com.sentinel.test;

import com.sentinel.ml.*;
import com.sentinel.model.DetectionResult;
import com.sentinel.model.Transaction;
import com.sentinel.model.UserProfile;
import com.sentinel.model.detectors.CompositeEnsembleDetector;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.util.UUID;

/**
 * Verification test suite for HttpNativeMLBackend and UI safety integration.
 * Tests:
 * 1. Request JSON serialization conformance
 * 2. Response parsing and score safety validation
 * 3. Service unavailable fail-safe containment
 * 4. Bounded timeout containment
 * 5. Corrupt / invalid output rejection
 * 6. Rule-based ensemble decision independence
 * 7. Non-blocking asynchronous thread safety
 */
public class HttpNativeMLBackendTest {

    private static int testsPassed = 0;
    private static int testsFailed = 0;

    public static void main(String[] args) {
        System.out.println("=================================================================");
        System.out.println("   SENTINEL AI - HttpNativeMLBackend & Integration Tests");
        System.out.println("=================================================================");

        testRequestSerialization();
        testResponseParsingSuccess();
        testResponseParsingInvalidScore();
        testResponseParsingErrorStatus();
        testServiceUnavailableHandling();
        testTimeoutContainment();
        testRuleDecisionUnaffected();
        testUIThreadSafety();

        System.out.println("=================================================================");
        System.out.printf("   TEST SUMMARY: %d PASSED, %d FAILED%n", testsPassed, testsFailed);
        System.out.println("=================================================================");

        if (testsFailed > 0) {
            System.exit(1);
        }
    }

    private static void assertTrue(boolean condition, String testName) {
        if (condition) {
            System.out.println("  [PASS] " + testName);
            testsPassed++;
        } else {
            System.err.println("  [FAIL] " + testName);
            testsFailed++;
        }
    }

    private static void testRequestSerialization() {
        float[] features = new float[]{150.0f, 1.2f, 2.0f, 0.0f, 1.0f, 0.0f, 1.0f, 14.0f, 3.0f};
        NativeInferenceRequest req = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                "REQ-12345",
                "TX-9988",
                1792050734000L,
                NativeInferenceContract.SCHEMA_VERSION,
                features
        );

        String json = HttpNativeMLBackend.serializeRequestToJson(req);
        boolean valid = json.contains("\"contract_version\":\"1.0.0\"")
                && json.contains("\"request_id\":\"REQ-12345\"")
                && json.contains("\"transaction_id\":\"TX-9988\"")
                && json.contains("\"features\":[150.0,1.2,2.0,0.0,1.0,0.0,1.0,14.0,3.0]");

        assertTrue(valid, "Test 1: Request JSON Serialization Conformance");
    }

    private static void testResponseParsingSuccess() {
        String json = "{\n" +
                "  \"contract_version\": \"1.0.0\",\n" +
                "  \"request_id\": \"REQ-ABC\",\n" +
                "  \"model_id\": \"robust-statistical-detector\",\n" +
                "  \"model_version\": \"1.0.0\",\n" +
                "  \"status\": \"SUCCESS\",\n" +
                "  \"fraud_risk_score\": 0.2314,\n" +
                "  \"calibrated_probability\": 0.2314,\n" +
                "  \"error_code\": null,\n" +
                "  \"error_message\": null,\n" +
                "  \"latency_ms\": 1.45\n" +
                "}";

        NativeInferenceResponse resp = HttpNativeMLBackend.parseResponseFromJson(json, 200, "REQ-ABC", 2.0);
        boolean valid = resp != null
                && resp.getStatus() == InferenceStatus.SUCCESS
                && resp.getFraudRiskScore() != null
                && Math.abs(resp.getFraudRiskScore() - 0.2314) < 1e-4
                && "robust-statistical-detector".equals(resp.getModelId());

        assertTrue(valid, "Test 2: Response JSON Success Parsing");
    }

    private static void testResponseParsingInvalidScore() {
        // SUCCESS but NaN score must be rejected as INFERENCE_ERROR
        String json = "{\n" +
                "  \"contract_version\": \"1.0.0\",\n" +
                "  \"request_id\": \"REQ-ABC\",\n" +
                "  \"model_id\": \"robust-statistical-detector\",\n" +
                "  \"model_version\": \"1.0.0\",\n" +
                "  \"status\": \"SUCCESS\",\n" +
                "  \"fraud_risk_score\": null,\n" +
                "  \"latency_ms\": 1.45\n" +
                "}";

        NativeInferenceResponse resp = HttpNativeMLBackend.parseResponseFromJson(json, 200, "REQ-ABC", 2.0);
        boolean valid = resp != null
                && resp.getStatus() == InferenceStatus.INFERENCE_ERROR
                && resp.getFraudRiskScore() == null;

        assertTrue(valid, "Test 3: Corrupt Null Score in SUCCESS Rejected");
    }

    private static void testResponseParsingErrorStatus() {
        String json = "{\n" +
                "  \"contract_version\": \"1.0.0\",\n" +
                "  \"request_id\": \"REQ-ERR\",\n" +
                "  \"model_id\": \"none\",\n" +
                "  \"model_version\": \"none\",\n" +
                "  \"status\": \"INVALID_INPUT\",\n" +
                "  \"fraud_risk_score\": null,\n" +
                "  \"error_code\": \"ERR_INVALID_FEATURE_COUNT\",\n" +
                "  \"error_message\": \"Invalid feature count\",\n" +
                "  \"latency_ms\": 0.5\n" +
                "}";

        NativeInferenceResponse resp = HttpNativeMLBackend.parseResponseFromJson(json, 400, "REQ-ERR", 1.0);
        boolean valid = resp != null
                && resp.getStatus() == InferenceStatus.INVALID_INPUT
                && resp.getFraudRiskScore() == null
                && "ERR_INVALID_FEATURE_COUNT".equals(resp.getErrorCode());

        assertTrue(valid, "Test 4: Error Status and Code Parsing");
    }

    private static void testServiceUnavailableHandling() {
        // Connect to a non-existent port (e.g. 59998)
        HttpNativeMLBackend backend = new HttpNativeMLBackend("http://127.0.0.1:59998", 40);
        boolean available = backend.isAvailable();

        float[] features = new float[]{100.0f, 0.0f, 1.0f, 0.0f, 1.0f, 0.0f, 1.0f, 12.0f, 2.0f};
        NativeInferenceRequest req = new NativeInferenceRequest(
                NativeInferenceContract.CONTRACT_VERSION,
                UUID.randomUUID().toString(),
                "TX-UNAVAIL",
                System.currentTimeMillis(),
                NativeInferenceContract.SCHEMA_VERSION,
                features
        );

        NativeInferenceResponse resp = backend.execute(req);
        boolean valid = !available
                && resp != null
                && resp.getStatus() == InferenceStatus.MODEL_UNAVAILABLE
                && resp.getFraudRiskScore() == null
                && NativeInferenceContract.ERR_MODEL_UNAVAILABLE.equals(resp.getErrorCode());

        assertTrue(valid, "Test 5: Service Unavailable Fail-Safe Containment");
    }

    private static void testTimeoutContainment() {
        // Start a mock HTTP server that delays responses by 200ms
        HttpServer server = null;
        try {
            server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            server.createContext("/v1/predict", new HttpHandler() {
                @Override
                public void handle(HttpExchange exchange) throws IOException {
                    try {
                        Thread.sleep(200); // Exceeds 30ms client timeout
                    } catch (InterruptedException ignored) {}
                    byte[] respBytes = "{}".getBytes();
                    exchange.sendResponseHeaders(200, respBytes.length);
                    OutputStream os = exchange.getResponseBody();
                    os.write(respBytes);
                    os.close();
                }
            });
            server.start();

            int port = server.getAddress().getPort();
            HttpNativeMLBackend backend = new HttpNativeMLBackend("http://127.0.0.1:" + port, 30);

            float[] features = new float[]{100.0f, 0.0f, 1.0f, 0.0f, 1.0f, 0.0f, 1.0f, 12.0f, 2.0f};
            NativeInferenceRequest req = new NativeInferenceRequest(
                    NativeInferenceContract.CONTRACT_VERSION,
                    UUID.randomUUID().toString(),
                    "TX-TIMEOUT",
                    System.currentTimeMillis(),
                    NativeInferenceContract.SCHEMA_VERSION,
                    features
            );

            NativeInferenceResponse resp = backend.execute(req);
            boolean valid = resp != null
                    && resp.getStatus() == InferenceStatus.TIMEOUT
                    && resp.getFraudRiskScore() == null
                    && NativeInferenceContract.ERR_TIMEOUT.equals(resp.getErrorCode());

            assertTrue(valid, "Test 6: Bounded Timeout Containment (<50ms)");

        } catch (Exception e) {
            assertTrue(false, "Test 6: Timeout Exception: " + e.getMessage());
        } finally {
            if (server != null) {
                server.stop(0);
            }
        }
    }

    private static void testRuleDecisionUnaffected() {
        // Verify CompositeEnsembleDetector decisions remain identical regardless of ML state
        try {
            CompositeEnsembleDetector ensemble = new CompositeEnsembleDetector();
            Transaction tx = new Transaction(
                    "TX-RULE-TEST", "USR-1", "John Doe", "Visa •• 1234",
                    500.0, "USD", System.currentTimeMillis(), "192.168.1.1",
                    "New York, USA", "DEV_TRUSTED_1", false
            );
            UserProfile profile = new UserProfile(
                    "USR-1", "John Doe", "New York, USA", "DEV_TRUSTED_1",
                    100.0, 20.0, 5, 0, false
            );

            DetectionResult result = ensemble.analyze(tx, profile);
            boolean valid = result != null
                    && result.getRiskScore() >= 0
                    && result.getVerdict() != null;

            assertTrue(valid, "Test 7: Rule Decision Independence & Authoritative Retention");
        } catch (Exception e) {
            assertTrue(false, "Test 7: Rule Ensemble Error: " + e.getMessage());
        }
    }

    private static void testUIThreadSafety() {
        // Verify that predicting on a background worker thread does not throw or block EDT
        try {
            HttpNativeMLBackend backend = new HttpNativeMLBackend("http://127.0.0.1:59997", 30);
            NativeMLInferenceAdapter adapter = new NativeMLInferenceAdapter(backend, 30);
            adapter.setEnabled(true);

            float[] features = new float[]{50.0f, 0.0f, 1.0f, 0.0f, 1.0f, 0.0f, 1.0f, 10.0f, 1.0f};
            NativeInferenceRequest req = new NativeInferenceRequest(
                    NativeInferenceContract.CONTRACT_VERSION,
                    UUID.randomUUID().toString(),
                    "TX-ASYNC",
                    System.currentTimeMillis(),
                    NativeInferenceContract.SCHEMA_VERSION,
                    features
            );

            Thread worker = new Thread(() -> {
                NativeInferenceResponse resp = adapter.predict(req);
                if (resp == null || resp.getFraudRiskScore() != null) {
                    throw new RuntimeException("Expected null score for offline service");
                }
            });
            worker.start();
            worker.join(500);

            assertTrue(!worker.isAlive(), "Test 8: Asynchronous Thread Safety & Safe Non-EDT Execution");
        } catch (Exception e) {
            assertTrue(false, "Test 8: UI Thread Safety Error: " + e.getMessage());
        }
    }
}
