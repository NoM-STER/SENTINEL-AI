package com.sentinel.test;

import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;

public class CaptureAdminDashboardScreenshot {
    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            try {
                System.out.println("=== CAPTURING ADMIN DASHBOARD SCREENSHOT ===");
                FraudDetectionEngine engine = new FraudDetectionEngine();

                FraudDetectionDashboard dashboard = new FraudDetectionDashboard(
                        engine,
                        "ADMIN",
                        "Admin",
                        "N/A",
                        "N/A"
                );
                dashboard.setVisible(true);

                new Thread(() -> {
                    try {
                        Thread.sleep(1500); // let UI lay out and receive some simulation events
                        int w = dashboard.getWidth();
                        int h = dashboard.getHeight();
                        BufferedImage image = new BufferedImage(w, h, BufferedImage.TYPE_INT_ARGB);
                        Graphics2D g2 = image.createGraphics();
                        dashboard.paint(g2);
                        g2.dispose();

                        File outFile = new File("admin_dashboard_current.png");
                        ImageIO.write(image, "PNG", outFile);
                        System.out.println("✔ Screenshot successfully captured: " + outFile.getAbsolutePath());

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
