package com.sentinel.test;

import com.sentinel.model.DetectionResult;
import com.sentinel.model.FeatureAttribution;
import com.sentinel.model.Transaction;
import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;

/**
 * Visual verification test for the Sentinel Forensic Investigation Dialog.
 * Launches the admin dashboard, triggers openForensicDialog on a sample transaction with
 * long feature attributions, captures a high-resolution screenshot of the rendered dialog,
 * and saves it to disk for visual verification.
 */
public class CaptureForensicDialogScreenshot {

    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            try {
                System.out.println("=== CAPTURING FORENSIC INVESTIGATION DIALOG SCREENSHOT ===");
                FraudDetectionEngine engine = new FraudDetectionEngine();

                FraudDetectionDashboard dashboard = new FraudDetectionDashboard(
                        engine,
                        "ADMIN",
                        "SecurityAnalyst_Admin",
                        "N/A",
                        "N/A"
                );
                dashboard.setVisible(true);

                // Create a representative transaction with attributions (including long descriptions)
                Transaction testTx = new Transaction(
                        "TX-9842-XAI",
                        "USR-7821-CORP",
                        "Eleanor Vance (Senior Treasury Director)",
                        "Visa •• 4912",
                        "Barclays",
                        18950.0,
                        "USD",
                        System.currentTimeMillis(),
                        "185.220.101.5",
                        "Kyiv, UA (Anomalous Route)",
                        "DEV_HASH_TOR_PROXY",
                        true
                );

                List<FeatureAttribution> attributions = new ArrayList<>();
                attributions.add(new FeatureAttribution(
                        "Tor Exit Node Detected",
                        +42.0,
                        true,
                        "Network routing analysis identified source IP traversing an active Tor anonymous relay and datacenter proxy network, heavily masking original origin."
                ));
                attributions.add(new FeatureAttribution(
                        "Extreme Outlier Order Amount",
                        +35.5,
                        true,
                        "Requested transaction value exceeds standard deviation threshold (Z-Score = 4.82) based on 90-day moving window for this customer profile."
                ));
                attributions.add(new FeatureAttribution(
                        "Velocity Burst (Rapid Swipes)",
                        +18.0,
                        true,
                        "Multiple high-frequency checkout authorization attempts detected across disjoint international geolocations within 3 minutes."
                ));
                attributions.add(new FeatureAttribution(
                        "Known Hardware Canvas Hash",
                        -15.0,
                        false,
                        "Browser canvas fingerprint and WebGL vendor telemetry match previously verified executive workstation."
                ));

                DetectionResult result = new DetectionResult(
                        94,
                        DetectionResult.Verdict.AUTO_BLOCKED,
                        "Tor / Proxy Masking & Extreme Value Spike",
                        attributions,
                        16.4
                );
                testTx.setResult(result);
                testTx.setAnalystStatus("PENDING");

                // Invoke private openForensicDialog via reflection
                Method method = FraudDetectionDashboard.class.getDeclaredMethod("openForensicDialog", Transaction.class);
                method.setAccessible(true);

                // Open dialog in background thread
                new Thread(() -> {
                    try {
                        Thread.sleep(800);
                        Window[] windows = Window.getWindows();
                        JDialog forensicDialog = null;
                        for (Window w : windows) {
                            if (w instanceof JDialog && w.isVisible()) {
                                forensicDialog = (JDialog) w;
                                break;
                            }
                        }

                        if (forensicDialog != null) {
                            int w = forensicDialog.getWidth();
                            int h = forensicDialog.getHeight();
                            BufferedImage image = new BufferedImage(w, h, BufferedImage.TYPE_INT_ARGB);
                            Graphics2D g2 = image.createGraphics();
                            forensicDialog.paint(g2);
                            g2.dispose();

                            File outFile = new File("forensic_dialog_dark_verification.png");
                            ImageIO.write(image, "PNG", outFile);
                            System.out.println("✔ Screenshot successfully captured: " + outFile.getAbsolutePath());

                            forensicDialog.dispose();
                            dashboard.dispose();
                            engine.stopSimulation();
                            System.out.println("=== VISUAL CAPTURE COMPLETED SUCCESSFULLY ===");
                            System.exit(0);
                        } else {
                            System.err.println("FAILED: Forensic dialog window not found!");
                            System.exit(1);
                        }
                    } catch (Exception ex) {
                        ex.printStackTrace();
                        System.exit(1);
                    }
                }).start();

                method.invoke(dashboard, testTx);

            } catch (Exception e) {
                e.printStackTrace();
                System.exit(1);
            }
        });
    }
}
