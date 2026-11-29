package com.sentinel.test;

import com.sentinel.ml.HttpNativeMLBackend;
import com.sentinel.ml.InferenceStatus;
import com.sentinel.ml.NativeInferenceResponse;
import com.sentinel.model.DetectionResult;
import com.sentinel.model.Transaction;
import com.sentinel.service.FraudDetectionEngine;

import java.io.BufferedReader;
import java.io.File;
import java.io.InputStreamReader;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;

/**
 * End-to-End Live Integration Verification against actual Python microservice (server.py).
 * Validates the 4 required scenarios:
 * 1. Live Python service: Normal transaction produces low advisory score (<0.40) and genuine model metadata.
 * 2. Live Python service: Anomalous transaction produces high advisory score (>0.70) while Java rule engine independently blocks.
 * 3. Stopped Python service: Application remains fully functional; status is MODEL_UNAVAILABLE with NO fabricated risk score.
 * 4. Restarted Python service: Automatic recovery; successful predictions resume without Java restart.
 */
public class LivePythonServiceIntegrationTest {

    private static Process pythonProcess;
    private static final String PYTHON_EXE;
    private static final String SERVER_SCRIPT;
    private static final String ML_DIR;

    static {
        // Resolve paths dynamically relative to working directory or user scratch
        File mlDir = new File("../sentinel-ml");
        if (!mlDir.exists()) {
            mlDir = new File("C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml");
        }
        ML_DIR = mlDir.getAbsolutePath();

        File venvPy = new File(mlDir, ".venv/Scripts/python.exe");
        if (venvPy.exists()) {
            PYTHON_EXE = venvPy.getAbsolutePath();
        } else {
            PYTHON_EXE = "python";
        }
        SERVER_SCRIPT = new File(mlDir, "src/inference/server.py").getAbsolutePath();
    }

    public static void main(String[] args) {
        System.out.println("=================================================================");
        System.out.println("   SENTINEL AI - Live Python Microservice E2E Integration Test");
        System.out.println("=================================================================");

        int passed = 0;
        int failed = 0;

        try {
            // 1. Ensure any old instance on port 8000 is stopped first
            stopPythonProcess();

            // 2. Start Python server
            System.out.println("[SETUP] Launching live Python server: " + PYTHON_EXE + " " + SERVER_SCRIPT);
            startPythonProcess();
            boolean ready = waitForHealth(8000, 10);
            if (!ready) {
                System.err.println("[ERROR] Failed to start Python server on port 8000 within 10s");
                System.exit(1);
            }
            System.out.println("[SETUP] Live Python microservice is HEALTHY on 127.0.0.1:8000");

            FraudDetectionEngine engine = new FraudDetectionEngine();
            // Connect to real running Python microservice on port 8000 with 150ms timeout
            HttpNativeMLBackend backend = new HttpNativeMLBackend("http://127.0.0.1:8000", 150);
            engine.getMlAdapter().setTimeoutMs(150);

            // ---- SCENARIO 1: Live Normal Transaction ----
            Transaction normalTx = new Transaction(
                    "TX-LIVE-NORM-01", "USR-ALICE", "Alice Smith", "Visa •• 4242",
                    45.00, "USD", System.currentTimeMillis(), "192.168.1.10",
                    "New York, USA", "DEV_TRUSTED_ALICE", false
            );
            DetectionResult r1 = engine.processTransactionSync(normalTx);
            NativeInferenceResponse resp1 = normalTx.getMlResponse();

            boolean s1Pass = r1 != null && r1.isApproved()
                    && resp1 != null
                    && resp1.getStatus() == InferenceStatus.SUCCESS
                    && resp1.getFraudRiskScore() != null
                    && resp1.getFraudRiskScore() < 0.40
                    && "robust-statistical-detector".equals(resp1.getModelId());

            if (s1Pass) {
                System.out.printf("  [PASS] Scenario 1: Normal Transaction (Advisory: %.4f, Model: %s, Verdict: %s)\n",
                        resp1.getFraudRiskScore(), resp1.getModelId(), r1.getVerdict());
                passed++;
            } else {
                System.err.println("  [FAIL] Scenario 1: Normal transaction evaluation failed. Response: " + resp1);
                failed++;
            }

            // ---- SCENARIO 2: Live Anomalous Transaction ----
            Transaction anomTx = new Transaction(
                    "TX-LIVE-ANOM-02", "USR-BOB", "Bob Attack", "Amex •• 9999",
                    15000.00, "USD", System.currentTimeMillis(), "185.220.101.5",
                    "Kyiv, UA", "DEV_UNRECOGNIZED_SPOOF", true
            );
            DetectionResult r2 = engine.processTransactionSync(anomTx);
            NativeInferenceResponse resp2 = anomTx.getMlResponse();

            boolean s2Pass = r2 != null && (r2.isBlocked() || r2.isChallenged())
                    && resp2 != null
                    && resp2.getStatus() == InferenceStatus.SUCCESS
                    && resp2.getFraudRiskScore() != null
                    && resp2.getFraudRiskScore() > 0.70;

            if (s2Pass) {
                System.out.printf("  [PASS] Scenario 2: Anomalous Transaction (Advisory: %.4f, Rule Intervention: %s)\n",
                        resp2.getFraudRiskScore(), r2.getVerdict());
                passed++;
            } else {
                System.err.println("  [FAIL] Scenario 2: Anomalous transaction evaluation failed. Score: "
                        + (resp2 != null ? resp2.getFraudRiskScore() : "null")
                        + ", Status: " + (resp2 != null ? resp2.getStatus() : "null")
                        + ", Verdict: " + (r2 != null ? r2.getVerdict() : "null")
                        + ", Error: " + (resp2 != null ? resp2.getErrorMessage() : "none"));
                failed++;
            }

            // ---- SCENARIO 3: Service Stopped Mid-Session ----
            System.out.println("[INFO] Stopping Python microservice to simulate server failure...");
            stopPythonProcess();
            Thread.sleep(200);

            Transaction offTx = new Transaction(
                    "TX-LIVE-OFFLINE-03", "USR-CHARLIE", "Charlie Brown", "Visa •• 1111",
                    80.00, "USD", System.currentTimeMillis(), "192.168.1.15",
                    "Chicago, USA", "DEV_TRUSTED_CHARLIE", false
            );
            DetectionResult r3 = engine.processTransactionSync(offTx);
            NativeInferenceResponse resp3 = offTx.getMlResponse();

            boolean s3Pass = r3 != null && r3.isApproved()
                    && resp3 != null
                    && (resp3.getStatus() == InferenceStatus.MODEL_UNAVAILABLE || resp3.getStatus() == InferenceStatus.INFERENCE_ERROR)
                    && resp3.getFraudRiskScore() == null; // Strictly NULL, no fabricated zero-risk score!

            if (s3Pass) {
                System.out.printf("  [PASS] Scenario 3: Python Stopped (Status: %s, Score: %s, Rule Verdict: %s)\n",
                        resp3.getStatus(), resp3.getFraudRiskScore(), r3.getVerdict());
                passed++;
            } else {
                System.err.println("  [FAIL] Scenario 3: Fail-safe behavior failed. Response: " + resp3);
                failed++;
            }

            // ---- SCENARIO 4: Service Restarted (Automatic Recovery) ----
            System.out.println("[INFO] Restarting Python microservice to verify automatic recovery...");
            startPythonProcess();
            boolean recovered = waitForHealth(8000, 10);
            if (!recovered) {
                System.err.println("[ERROR] Failed to restart Python server on port 8000");
                failed++;
            } else {
                Transaction recTx = new Transaction(
                        "TX-LIVE-REC-04", "USR-DANA", "Dana White", "Mastercard •• 5555",
                        120.00, "USD", System.currentTimeMillis(), "192.168.1.20",
                        "Boston, USA", "DEV_TRUSTED_DANA", false
                );
                DetectionResult r4 = engine.processTransactionSync(recTx);
                NativeInferenceResponse resp4 = recTx.getMlResponse();

                boolean s4Pass = r4 != null && r4.isApproved()
                        && resp4 != null
                        && resp4.getStatus() == InferenceStatus.SUCCESS
                        && resp4.getFraudRiskScore() != null;

                if (s4Pass) {
                    System.out.printf("  [PASS] Scenario 4: Python Restarted Recovery (Advisory: %.4f, Model: %s, Restored: %s)\n",
                            resp4.getFraudRiskScore(), resp4.getModelId(), r4.isApproved());
                    passed++;
                } else {
                    System.err.println("  [FAIL] Scenario 4: Automatic recovery failed. Response: " + resp4);
                    failed++;
                }
            }

        } catch (Exception e) {
            e.printStackTrace();
            failed++;
        } finally {
            // Clean up live Python server
            stopPythonProcess();
        }

        System.out.println("=================================================================");
        System.out.printf("   LIVE E2E INTEGRATION SUMMARY: %d PASSED, %d FAILED\n", passed, failed);
        System.out.println("=================================================================");

        if (failed > 0) {
            System.exit(1);
        }
    }

    private static void startPythonProcess() throws Exception {
        ProcessBuilder pb = new ProcessBuilder(PYTHON_EXE, SERVER_SCRIPT, "--port", "8000");
        pb.directory(new File(ML_DIR));
        pb.redirectErrorStream(true);
        pythonProcess = pb.start();
    }

    private static void stopPythonProcess() {
        if (pythonProcess != null && pythonProcess.isAlive()) {
            pythonProcess.destroyForcibly();
            pythonProcess = null;
        }
        // Force kill port 8000 via PowerShell if any orphan exists
        try {
            ProcessBuilder pb = new ProcessBuilder("powershell", "-NoProfile", "-Command",
                    "$conn = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue; " +
                    "if ($conn) { foreach ($c in $conn) { Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue } }");
            Process p = pb.start();
            p.waitFor();
        } catch (Exception ignored) {}
    }

    private static boolean waitForHealth(int port, int maxSeconds) {
        HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofMillis(500)).build();
        HttpRequest req = HttpRequest.newBuilder()
                .uri(URI.create("http://127.0.0.1:" + port + "/health"))
                .timeout(Duration.ofMillis(500))
                .GET()
                .build();

        for (int i = 0; i < maxSeconds * 4; i++) {
            try {
                HttpResponse<String> resp = client.send(req, HttpResponse.BodyHandlers.ofString());
                if (resp.statusCode() == 200 && resp.body().contains("\"status\": \"UP\"")) {
                    return true;
                }
            } catch (Exception ignored) {}
            try {
                Thread.sleep(250);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return false;
            }
        }
        return false;
    }
}
