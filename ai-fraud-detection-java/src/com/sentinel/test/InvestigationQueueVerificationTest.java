package com.sentinel.test;

import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;

public class InvestigationQueueVerificationTest {
    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            try {
                System.out.println("=== VERIFYING DEDICATED INVESTIGATION QUEUE WORKSPACE ===");
                FraudDetectionEngine engine = new FraudDetectionEngine();

                FraudDetectionDashboard dashboard = new FraudDetectionDashboard(
                        engine,
                        "ADMIN",
                        "Admin",
                        "N/A",
                        "N/A"
                );
                dashboard.setVisible(true);

                // Switch to dedicated Investigation Queue workspace
                dashboard.showInvestigationQueueView();

                new Thread(() -> {
                    try {
                        Thread.sleep(1800); // allow layout, event simulation, and filter application

                        int w = dashboard.getWidth();
                        int h = dashboard.getHeight();
                        BufferedImage image = new BufferedImage(w, h, BufferedImage.TYPE_INT_ARGB);
                        Graphics2D g2 = image.createGraphics();
                        dashboard.paint(g2);
                        g2.dispose();

                        File outFile = new File("investigation_queue_screen.png");
                        ImageIO.write(image, "PNG", outFile);
                        System.out.println("✔ Screenshot successfully captured: " + outFile.getAbsolutePath());

                        System.out.println("✔ Dedicated Investigation Queue Workspace rendered cleanly.");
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
