package com.sentinel.test;

import com.sentinel.dao.TransactionDAO;
import com.sentinel.model.DetectionResult;
import com.sentinel.model.Transaction;
import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;

import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;
import java.util.List;
import javax.imageio.ImageIO;

public class SecurityAuditRegressionTest {

    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            try {
                System.out.println("=== SENTINEL AI SECURITY AUDIT REGRESSION TEST ===");
                FraudDetectionEngine engine = new FraudDetectionEngine();
                TransactionDAO dao = engine.getTransactionDAO();

                // -------------------------------------------------------------
                // 1. TEST: Scoping & Isolation against shared card masks
                // -------------------------------------------------------------
                System.out.println("\n[CHECK 1] Testing Strict Ownership Isolation...");
                String alice = "Alice Hunter";
                String bob = "Bob Jenkins";
                String sharedMask = "Visa •• 9999";

                // Seed distinct transaction for Alice using the shared card mask
                Transaction txAlice = new Transaction(
                        "TX-AUDIT-ALICE",
                        "USR-ALICE-1",
                        alice,
                        sharedMask,
                        "Chase",
                        120.00,
                        "USD",
                        System.currentTimeMillis() - 5000,
                        "192.168.1.10",
                        "London, UK",
                        "DEV_ALICE",
                        false
                );
                txAlice.setResult(new DetectionResult(10, DetectionResult.Verdict.APPROVED, "Safe Transaction", java.util.Collections.emptyList(), 5.0));
                dao.save(txAlice);

                // Seed distinct transaction for Bob using the SAME shared card mask
                Transaction txBob = new Transaction(
                        "TX-AUDIT-BOB",
                        "USR-BOB-1",
                        bob,
                        sharedMask,
                        "Chase",
                        250.00,
                        "USD",
                        System.currentTimeMillis() - 2000,
                        "192.168.1.20",
                        "Austin, US",
                        "DEV_BOB",
                        false
                );
                txBob.setResult(new DetectionResult(70, DetectionResult.Verdict.CHALLENGE_3DS, "Geo-Velocity Anomaly", java.util.Collections.emptyList(), 9.0));
                dao.save(txBob);

                // Query for Alice: Bob's transaction must NOT be visible even though card_masked matches
                List<Transaction> aliceHistory = dao.findByOwner(alice, sharedMask, 50);
                boolean bobExposedToAlice = false;
                for (Transaction t : aliceHistory) {
                    if (bob.equalsIgnoreCase(t.getUserFullName())) {
                        bobExposedToAlice = true;
                    }
                }
                if (bobExposedToAlice) {
                    throw new IllegalStateException("CRITICAL REGRESSION: Bob's transaction was leaked to Alice due to shared card mask!");
                }
                System.out.println("✔ PASS: Strict User Isolation verified (Zero cross-account leakage on shared card masks).");

                // -------------------------------------------------------------
                // 2. TEST: Role-Gated Controls Visibility in User Dashboard
                // -------------------------------------------------------------
                System.out.println("\n[CHECK 2] Testing User Dashboard Control Visibility...");
                FraudDetectionDashboard userDashboard = new FraudDetectionDashboard(
                        engine,
                        "USER",
                        alice,
                        sharedMask,
                        "Chase"
                );

                // Inspect all buttons in the frame hierarchy
                boolean userHasStreamControl = hasButtonWithText(userDashboard, "Pause Telemetry")
                        || hasButtonWithText(userDashboard, "Resume Telemetry");
                boolean userHasAttackButton = hasButtonWithText(userDashboard, "Simulate Fraud Attack");
                boolean userHasLogout = hasButtonWithText(userDashboard, "Logout / Switch Account");

                if (userHasStreamControl) {
                    throw new IllegalStateException("SECURITY VIOLATION: Telemetry toggle button visible to standard user!");
                }
                if (userHasAttackButton) {
                    throw new IllegalStateException("SECURITY VIOLATION: Simulate Fraud Attack button visible to standard user!");
                }
                if (!userHasLogout) {
                    throw new IllegalStateException("REGRESSION: Logout button missing from standard user dashboard!");
                }
                System.out.println("✔ PASS: User Dashboard header controls correctly restricted (Telemetry/Attack buttons hidden).");

                // -------------------------------------------------------------
                // 3. TEST: Role-Gated Controls Visibility in Admin Dashboard
                // -------------------------------------------------------------
                System.out.println("\n[CHECK 3] Testing Admin Dashboard Control Visibility...");
                FraudDetectionDashboard adminDashboard = new FraudDetectionDashboard(
                        engine,
                        "ADMIN",
                        "Admin",
                        "N/A",
                        "N/A"
                );

                boolean adminHasStreamControl = hasButtonWithText(adminDashboard, "Pause Telemetry")
                        || hasButtonWithText(adminDashboard, "Resume Telemetry");
                boolean adminHasAttackButton = hasButtonWithText(adminDashboard, "Simulate Fraud Attack");
                boolean adminHasLogout = hasButtonWithText(adminDashboard, "Logout / Switch Account");

                if (!adminHasStreamControl) {
                    throw new IllegalStateException("REGRESSION: Admin dashboard missing Telemetry toggle button!");
                }
                if (!adminHasAttackButton) {
                    throw new IllegalStateException("REGRESSION: Admin dashboard missing Simulate Fraud Attack button!");
                }
                if (!adminHasLogout) {
                    throw new IllegalStateException("REGRESSION: Admin dashboard missing Logout button!");
                }
                System.out.println("✔ PASS: Admin Dashboard controls fully operational and intact.");

                // Capture verified screenshot of the hardened user dashboard
                userDashboard.setVisible(true);
                Timer timer = new Timer(1000, evt -> {
                    try {
                        BufferedImage image = new BufferedImage(userDashboard.getWidth(), userDashboard.getHeight(), BufferedImage.TYPE_INT_RGB);
                        Graphics2D g2 = image.createGraphics();
                        userDashboard.paint(g2);
                        g2.dispose();

                        File out = new File("user_dashboard_hardened.png");
                        ImageIO.write(image, "PNG", out);
                        System.out.println("\nCaptured hardened dashboard image to: " + out.getAbsolutePath());

                        userDashboard.dispose();
                        adminDashboard.dispose();
                        engine.stopSimulation();
                        System.out.println("\nALL SECURITY AUDIT REGRESSION CHECKS PASSED WITH ZERO ERRORS.");
                        System.exit(0);
                    } catch (Exception e) {
                        e.printStackTrace();
                        System.exit(1);
                    }
                });
                timer.setRepeats(false);
                timer.start();

            } catch (Exception ex) {
                System.err.println("\nTEST FAILED: " + ex.getMessage());
                ex.printStackTrace();
                System.exit(1);
            }
        });
    }

    private static boolean hasButtonWithText(Container container, String textSubstring) {
        for (Component c : container.getComponents()) {
            if (c instanceof JButton) {
                String btnText = ((JButton) c).getText();
                if (btnText != null && btnText.contains(textSubstring)) {
                    return true;
                }
            } else if (c instanceof Container) {
                if (hasButtonWithText((Container) c, textSubstring)) {
                    return true;
                }
            }
        }
        return false;
    }
}
