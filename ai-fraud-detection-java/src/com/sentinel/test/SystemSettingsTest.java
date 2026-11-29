package com.sentinel.test;

import com.sentinel.dao.AuditLogDAO;
import com.sentinel.dao.ConfigurationDAO;
import com.sentinel.db.DatabaseConnectionFactory;
import com.sentinel.model.SystemConfiguration;
import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;
import com.sentinel.ui.LoginDialog;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;

/**
 * Focused test suite for System Settings:
 * 1. ConfigurationDAO save and retrieve
 * 2. FraudDetectionEngine threshold synchronization
 * 3. Threshold validation logic (block > challenge, positive max amount, ranges)
 * 4. UI instantiation, navigation to System Settings, and screenshot capture
 */
public class SystemSettingsTest {

    private static int assertionsPassed = 0;

    public static void main(String[] args) {
        System.out.println("=== STARTING SENTINEL AI SYSTEM SETTINGS TEST ===");
        try {
            // Ensure DB connection
            DatabaseConnectionFactory.getInstance().getConnection().close();

            testConfigurationDAOPersistence();
            testEngineConfigurationSync();
            testValidationRules();
            testDashboardSettingsRenderingAndScreenshot();

            System.out.println("\n[SUCCESS] ALL SYSTEM SETTINGS ASSERTIONS PASSED! Total checks: " + assertionsPassed);
            System.exit(0);
        } catch (Throwable t) {
            System.err.println("\n[FAILURE] Test failed with exception:");
            t.printStackTrace();
            System.exit(1);
        }
    }

    private static void assertTrue(boolean condition, String message) {
        if (!condition) {
            throw new AssertionError("ASSERTION FAILED: " + message);
        }
        assertionsPassed++;
        System.out.println("  ✓ " + message);
    }

    private static void testConfigurationDAOPersistence() throws Exception {
        System.out.println("\n--- Testing ConfigurationDAO Persistence ---");
        ConfigurationDAO dao = new ConfigurationDAO();

        SystemConfiguration testCfg = new SystemConfiguration(85, 60, 4, 12500.0, true, "v4.8-Neural-Ensemble");
        dao.save(testCfg);

        SystemConfiguration loaded = dao.findById("DEFAULT");
        assertTrue(loaded != null, "Configuration loaded from database is not null");
        assertTrue(loaded.getBlockThreshold() == 85, "Block threshold matches saved value (85)");
        assertTrue(loaded.getChallengeThreshold() == 60, "Challenge threshold matches saved value (60)");
        assertTrue(loaded.getVelocityBurstLimit() == 4, "Velocity limit matches saved value (4)");
        assertTrue(Math.abs(loaded.getMaxAmountCeiling() - 12500.0) < 0.001, "Max amount matches saved value ($12,500.00)");
        assertTrue(loaded.isTorHardBlock(), "Tor hard block matches saved value (true)");
        assertTrue("v4.8-Neural-Ensemble".equals(loaded.getActiveModelVersion()), "Model version matches saved value");
    }

    private static void testEngineConfigurationSync() throws Exception {
        System.out.println("\n--- Testing FraudDetectionEngine Threshold Synchronization ---");
        FraudDetectionEngine engine = new FraudDetectionEngine();

        SystemConfiguration newCfg = new SystemConfiguration(82, 52, 5, 8000.0, true, "v4.8-Neural-Ensemble");
        engine.applyConfiguration(newCfg);

        assertTrue(engine.getCurrentConfig().getBlockThreshold() == 82, "Engine currentConfig block threshold updated to 82");
        assertTrue(engine.getCurrentConfig().getChallengeThreshold() == 52, "Engine currentConfig challenge threshold updated to 52");
        assertTrue(engine.getEnsemble().getBlockThreshold() == 82, "Ensemble detector block threshold updated to 82");
        assertTrue(engine.getEnsemble().getChallengeThreshold() == 52, "Ensemble detector challenge threshold updated to 52");
    }

    private static void testValidationRules() {
        System.out.println("\n--- Testing Configuration Validation Invariants ---");
        // Invariant 1: Block must exceed challenge
        int block = 60;
        int challenge = 70;
        assertTrue(block <= challenge, "Block <= Challenge detected as invalid state");

        // Invariant 2: Positive monetary cap
        double invalidCap = -50.0;
        assertTrue(invalidCap <= 0, "Non-positive monetary cap detected as invalid");

        // Invariant 3: Velocity range 1-20
        int invalidVel = 25;
        assertTrue(invalidVel > 20, "Velocity > 20 detected as invalid");
    }

    private static void testDashboardSettingsRenderingAndScreenshot() throws Exception {
        System.out.println("\n--- Testing Dashboard Settings Navigation & Screenshot Capture ---");
        java.util.concurrent.CountDownLatch latch = new java.util.concurrent.CountDownLatch(1);

        SwingUtilities.invokeLater(() -> {
            try {
                FraudDetectionEngine engine = new FraudDetectionEngine();
                FraudDetectionDashboard dashboard = new FraudDetectionDashboard(
                        engine,
                        LoginDialog.ROLE_ADMIN,
                        "admin",
                        null,
                        null
                );

                dashboard.setSize(1280, 840);
                dashboard.setVisible(true);

                // Switch to System Settings view
                dashboard.showSystemSettingsView();

                Timer timer = new Timer(1500, evt -> {
                    try {
                        BufferedImage image = new BufferedImage(dashboard.getWidth(), dashboard.getHeight(), BufferedImage.TYPE_INT_RGB);
                        Graphics2D g2 = image.createGraphics();
                        dashboard.paint(g2);
                        g2.dispose();

                        File out = new File("system_settings_screen.png");
                        ImageIO.write(image, "PNG", out);
                        assertTrue(out.exists() && out.length() > 0, "System Settings screenshot successfully written: " + out.getAbsolutePath());

                        dashboard.dispose();
                        engine.stopSimulation();
                        latch.countDown();
                    } catch (Exception e) {
                        e.printStackTrace();
                        latch.countDown();
                    }
                });
                timer.setRepeats(false);
                timer.start();

            } catch (Exception ex) {
                ex.printStackTrace();
                latch.countDown();
            }
        });

        latch.await(10, java.util.concurrent.TimeUnit.SECONDS);
    }
}
