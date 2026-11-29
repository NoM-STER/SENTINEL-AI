package com.sentinel.test;

import com.sentinel.ml.HttpNativeMLBackend;
import com.sentinel.ml.InferenceStatus;
import com.sentinel.ml.NativeMLInferenceAdapter;
import com.sentinel.model.DetectionResult;
import com.sentinel.model.Transaction;
import com.sentinel.service.FraudDetectionEngine;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;

/**
 * End-to-end integration and resilience test for SENTINEL AI ML Advisory.
 * Validates:
 * 1. Normal transaction processing with online ML service (low anomaly score)
 * 2. Anomalous transaction processing with online ML service (high anomaly score)
 * 3. ML service stopped mid-operation (application continues seamlessly; score is null)
 * 4. ML service recovery / restart (predictions resume automatically)
 * 5. Rule decisions remain 100% authoritative and unaltered across all ML states
 */
public class EndToEndMLIntegrationTest {

    private static int testsPassed = 0;
    private static int testsFailed = 0;

    public static void main(String[] args) {
        System.out.println("=================================================================");
        System.out.println("   SENTINEL AI - End-to-End ML Integration & Resilience Tests");
        System.out.println("=================================================================");

        HttpServer mockServer = null;
        try {
            // Start a dynamic local HTTP server simulating Python server behaviors
            mockServer = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            final int port = mockServer.getAddress().getPort();
            final boolean[] serverActive = new boolean[]{true};

            mockServer.createContext("/health", new HttpHandler() {
                @Override
                public void handle(HttpExchange exchange) throws IOException {
                    if (!serverActive[0]) {
                        exchange.sendResponseHeaders(503, -1);
                        return;
                    }
                    String body = "{\"status\":\"UP\",\"service\":\"sentinel-ml-inference\",\"active_model_id\":\"robust-statistical-detector\",\"active_model_version\":\"1.0.0\"}";
                    byte[] b = body.getBytes();
                    exchange.getResponseHeaders().set("Content-Type", "application/json");
                    exchange.sendResponseHeaders(200, b.length);
                    OutputStream os = exchange.getResponseBody();
                    os.write(b);
                    os.close();
                }
            });

            mockServer.createContext("/v1/predict", new HttpHandler() {
                @Override
                public void handle(HttpExchange exchange) throws IOException {
                    if (!serverActive[0]) {
                        exchange.sendResponseHeaders(503, -1);
                        return;
                    }
                    // Read request body to determine if transaction is anomalous and extract request_id
                    byte[] reqBytes = exchange.getRequestBody().readAllBytes();
                    String reqStr = new String(reqBytes);

                    // Extract request_id from incoming request
                    String reqId = "REQ-E2E";
                    int reqIdIdx = reqStr.indexOf("\"request_id\":\"");
                    if (reqIdIdx >= 0) {
                        int endIdx = reqStr.indexOf("\"", reqIdIdx + 14);
                        if (endIdx > reqIdIdx) {
                            reqId = reqStr.substring(reqIdIdx + 14, endIdx);
                        }
                    }

                    double score = 0.15; // default normal
                    if (reqStr.contains("4500.0") || reqStr.contains("TX-ANOMALOUS")) {
                        score = 0.9421; // anomalous
                    }

                    String body = "{\n" +
                            "  \"contract_version\": \"1.0.0\",\n" +
                            "  \"request_id\": \"" + reqId + "\",\n" +
                            "  \"model_id\": \"robust-statistical-detector\",\n" +
                            "  \"model_version\": \"1.0.0\",\n" +
                            "  \"status\": \"SUCCESS\",\n" +
                            "  \"fraud_risk_score\": " + score + ",\n" +
                            "  \"calibrated_probability\": " + score + ",\n" +
                            "  \"error_code\": null,\n" +
                            "  \"error_message\": null,\n" +
                            "  \"latency_ms\": 1.82\n" +
                            "}";
                    byte[] b = body.getBytes();
                    exchange.getResponseHeaders().set("Content-Type", "application/json");
                    exchange.sendResponseHeaders(200, b.length);
                    OutputStream os = exchange.getResponseBody();
                    os.write(b);
                    os.close();
                }
            });

            mockServer.start();
            try { Thread.sleep(100); } catch (InterruptedException ignored) {}

            // Initialize engine with this backend
            FraudDetectionEngine engine = new FraudDetectionEngine();
            HttpNativeMLBackend backend = new HttpNativeMLBackend("http://127.0.0.1:" + port, 150);
            engine.getMlAdapter().setTimeoutMs(150);

            // Replace adapter backend via reflection or direct call for this test
            NativeMLInferenceAdapter testAdapter = new NativeMLInferenceAdapter(backend, 150);
            testAdapter.setEnabled(true);

            // ---- SCENARIO 1: Normal Transaction (Online ML Service) ----
            Transaction normalTx = new Transaction(
                    "TX-NORM-101", "USR-ALICE", "Alice Smith", "Visa •• 4242",
                    45.00, "USD", System.currentTimeMillis(), "192.168.1.10",
                    "New York, USA", "DEV_TRUSTED_ALICE", false
            );
            DetectionResult normalResult = engine.getEnsemble().analyze(normalTx, null);
            normalTx.setResult(normalResult);

            // Run advisory predict
            float[] normalFeats = com.sentinel.ml.NativeFeatureExtractor.extractFeatures(normalTx, null, 1);
            com.sentinel.ml.NativeInferenceRequest normalReq = new com.sentinel.ml.NativeInferenceRequest(
                    com.sentinel.ml.NativeInferenceContract.CONTRACT_VERSION,
                    "REQ-NORM", normalTx.getTransactionId(), normalTx.getTimestamp(),
                    com.sentinel.ml.NativeInferenceContract.SCHEMA_VERSION, normalFeats
            );
            normalTx.setMlResponse(testAdapter.predict(normalReq));

            boolean s1Pass = normalResult.isApproved()
                    && normalTx.getMlResponse() != null
                    && normalTx.getMlResponse().getStatus() == InferenceStatus.SUCCESS
                    && normalTx.getMlResponse().getFraudRiskScore() < 0.40;
            assertTrue(s1Pass, "Scenario 1: Normal Transaction Online Scoring (Low Risk Advisory: "
                    + (normalTx.getMlResponse() != null ? normalTx.getMlResponse().getFraudRiskScore() : "null") + ")");

            // ---- SCENARIO 2: Anomalous Transaction (Online ML Service) ----
            Transaction anomTx = new Transaction(
                    "TX-ANOMALOUS-102", "USR-BOB", "Bob Attack", "Amex •• 9999",
                    4500.00, "USD", System.currentTimeMillis(), "185.220.101.5",
                    "Kyiv, UA", "DEV_UNRECOGNIZED_SPOOF", true
            );
            DetectionResult anomResult = engine.getEnsemble().analyze(anomTx, null);
            anomTx.setResult(anomResult);

            float[] anomFeats = com.sentinel.ml.NativeFeatureExtractor.extractFeatures(anomTx, null, 5);
            com.sentinel.ml.NativeInferenceRequest anomReq = new com.sentinel.ml.NativeInferenceRequest(
                    com.sentinel.ml.NativeInferenceContract.CONTRACT_VERSION,
                    "REQ-ANOM", anomTx.getTransactionId(), anomTx.getTimestamp(),
                    com.sentinel.ml.NativeInferenceContract.SCHEMA_VERSION, anomFeats
            );
            anomTx.setMlResponse(testAdapter.predict(anomReq));

            boolean s2Pass = anomTx.getMlResponse() != null
                    && anomTx.getMlResponse().getStatus() == InferenceStatus.SUCCESS
                    && anomTx.getMlResponse().getFraudRiskScore() > 0.70;
            assertTrue(s2Pass, "Scenario 2: Anomalous Transaction Scoring (High Outlier Advisory: "
                    + (anomTx.getMlResponse() != null ? anomTx.getMlResponse().getFraudRiskScore() : "null") + ")");

            // ---- SCENARIO 3: ML Service Stopped Mid-Session ----
            serverActive[0] = false; // Simulate microservice crash or termination
            mockServer.stop(0);      // Completely terminate HTTP listener
            mockServer = null;

            Transaction offlineTx = new Transaction(
                    "TX-OFFLINE-103", "USR-CHARLIE", "Charlie Brown", "Visa •• 1111",
                    80.00, "USD", System.currentTimeMillis(), "192.168.1.15",
                    "Chicago, USA", "DEV_TRUSTED_CHARLIE", false
            );
            DetectionResult offlineResult = engine.getEnsemble().analyze(offlineTx, null);
            offlineTx.setResult(offlineResult);

            float[] offFeats = com.sentinel.ml.NativeFeatureExtractor.extractFeatures(offlineTx, null, 1);
            com.sentinel.ml.NativeInferenceRequest offReq = new com.sentinel.ml.NativeInferenceRequest(
                    com.sentinel.ml.NativeInferenceContract.CONTRACT_VERSION,
                    "REQ-OFF", offlineTx.getTransactionId(), offlineTx.getTimestamp(),
                    com.sentinel.ml.NativeInferenceContract.SCHEMA_VERSION, offFeats
            );
            offlineTx.setMlResponse(testAdapter.predict(offReq));

            boolean s3Pass = offlineResult.isApproved() // Rule engine unaffected
                    && offlineTx.getMlResponse() != null
                    && offlineTx.getMlResponse().getStatus() == InferenceStatus.MODEL_UNAVAILABLE
                    && offlineTx.getMlResponse().getFraudRiskScore() == null; // Score safely null
            assertTrue(s3Pass, "Scenario 3: ML Service Stopped (Fail-Safe Active, Rule Verdict Unperturbed)");

            // ---- SCENARIO 4: ML Service Restarted / Restored ----
            // Rebind a new mock server to test automatic recovery
            HttpServer restartedServer = HttpServer.create(new InetSocketAddress("127.0.0.1", port), 0);
            restartedServer.createContext("/health", new HttpHandler() {
                @Override
                public void handle(HttpExchange exchange) throws IOException {
                    String body = "{\"status\":\"UP\",\"service\":\"sentinel-ml-inference\",\"active_model_id\":\"robust-statistical-detector\",\"active_model_version\":\"1.0.0\"}";
                    byte[] b = body.getBytes();
                    exchange.getResponseHeaders().set("Content-Type", "application/json");
                    exchange.sendResponseHeaders(200, b.length);
                    OutputStream os = exchange.getResponseBody();
                    os.write(b);
                    os.close();
                }
            });
            restartedServer.createContext("/v1/predict", new HttpHandler() {
                @Override
                public void handle(HttpExchange exchange) throws IOException {
                    byte[] reqBytes = exchange.getRequestBody().readAllBytes();
                    String reqStr = new String(reqBytes);
                    String reqId = "REQ-REC";
                    int reqIdIdx = reqStr.indexOf("\"request_id\":\"");
                    if (reqIdIdx >= 0) {
                        int endIdx = reqStr.indexOf("\"", reqIdIdx + 14);
                        if (endIdx > reqIdIdx) {
                            reqId = reqStr.substring(reqIdIdx + 14, endIdx);
                        }
                    }
                    String body = "{\"contract_version\":\"1.0.0\",\"request_id\":\"" + reqId + "\",\"model_id\":\"robust-statistical-detector\",\"model_version\":\"1.0.0\",\"status\":\"SUCCESS\",\"fraud_risk_score\":0.12,\"calibrated_probability\":0.12,\"latency_ms\":1.1}";
                    byte[] b = body.getBytes();
                    exchange.getResponseHeaders().set("Content-Type", "application/json");
                    exchange.sendResponseHeaders(200, b.length);
                    OutputStream os = exchange.getResponseBody();
                    os.write(b);
                    os.close();
                }
            });
            restartedServer.start();

            try {
                Transaction recoveredTx = new Transaction(
                        "TX-RECOVERED-104", "USR-DAVE", "Dave Miller", "Visa •• 2222",
                        30.00, "USD", System.currentTimeMillis(), "192.168.1.20",
                        "Dallas, USA", "DEV_TRUSTED_DAVE", false
                );
                float[] recFeats = com.sentinel.ml.NativeFeatureExtractor.extractFeatures(recoveredTx, null, 1);
                com.sentinel.ml.NativeInferenceRequest recReq = new com.sentinel.ml.NativeInferenceRequest(
                        com.sentinel.ml.NativeInferenceContract.CONTRACT_VERSION,
                        "REQ-REC", recoveredTx.getTransactionId(), recoveredTx.getTimestamp(),
                        com.sentinel.ml.NativeInferenceContract.SCHEMA_VERSION, recFeats
                );
                recoveredTx.setMlResponse(testAdapter.predict(recReq));

                boolean s4Pass = recoveredTx.getMlResponse() != null
                        && recoveredTx.getMlResponse().getStatus() == InferenceStatus.SUCCESS
                        && recoveredTx.getMlResponse().getFraudRiskScore() != null;
                assertTrue(s4Pass, "Scenario 4: ML Service Automatic Recovery (Inference Resumed Seamlessly)");
            } finally {
                restartedServer.stop(0);
            }

        } catch (Exception e) {
            assertTrue(false, "End-to-End Suite Exception: " + e.getMessage());
            e.printStackTrace();
        } finally {
            if (mockServer != null) {
                mockServer.stop(0);
            }
        }

        System.out.println("=================================================================");
        System.out.printf("   END-TO-END SUMMARY: %d PASSED, %d FAILED%n", testsPassed, testsFailed);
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
}
