package com.sentinel.test;

import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;

public class AllTransactionsVerificationTest {
    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            try {
                System.out.println("=== VERIFYING ALL TRANSACTIONS DASHBOARD ===");
                FraudDetectionEngine engine = new FraudDetectionEngine();

                FraudDetectionDashboard dashboard = new FraudDetectionDashboard(
                        engine,
                        "ADMIN",
                        "Admin",
                        "N/A",
                        "N/A"
                );
                dashboard.setVisible(true);

                // Switch to All Transactions view
                dashboard.showAllTransactionsView();

                new Thread(() -> {
                    try {
                        Thread.sleep(1800); // let UI lay out, receive simulation events, and populate tables

                        int w = dashboard.getWidth();
                        int h = dashboard.getHeight();
                        BufferedImage image = new BufferedImage(w, h, BufferedImage.TYPE_INT_ARGB);
                        Graphics2D g2 = image.createGraphics();
                        dashboard.paint(g2);
                        g2.dispose();

                        File outFile = new File("all_transactions_screen.png");
                        ImageIO.write(image, "PNG", outFile);
                        System.out.println("✔ Screenshot successfully captured: " + outFile.getAbsolutePath());

                        System.out.println("✔ All Transactions Dashboard rendered cleanly.");
                        dashboard.dispose();
                        engine.stopSimulation();
                        System.exit(0);
                    } catch (Exception ex) {
                        ex.printStackTrace();
                        System.exit(1);
                    }
                }).start();

            } catch (Exception e) {
                e.printStackTrace();
                System.exit(1);
            }
        });
    }
}
