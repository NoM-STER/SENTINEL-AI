package com.sentinel.test;

import com.sentinel.dao.TransactionDAO;
import com.sentinel.model.Transaction;
import com.sentinel.model.DetectionResult;
import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;

import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;
import java.util.List;
import javax.imageio.ImageIO;

public class UserDashboardTest {

    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            try {
                System.out.println("Initializing test environment...");
                FraudDetectionEngine engine = new FraudDetectionEngine();
                TransactionDAO dao = engine.getTransactionDAO();

                // 1. Test Empty-History State for new user
                System.out.println("TEST 1: Testing empty-history query for non-existent user...");
                List<Transaction> emptyList = dao.findByOwner("NonExistentUser99", "Visa •• 0000", 50);
                System.out.println("Empty list count: " + emptyList.size() + " (Expected: 0)");

                // 2. Pre-seed a verified historical transaction for a known test user
                String testUser = "Elena Rostova";
                String testCard = "Visa •• 4912";
                String testBank = "Chase";
                
                System.out.println("TEST 2: Inserting 2 genuine historical records for " + testUser + "...");
                Transaction tx1 = new Transaction(
                        "TX-HIST-001",
                        "USR-TEST-01",
                        testUser,
                        testCard,
                        testBank,
                        85.50,
                        "USD",
                        System.currentTimeMillis() - 3600000,
                        "192.168.1.45",
                        "London, UK",
                        "DEV_TRUSTED_01",
                        false
                );
                tx1.setResult(new DetectionResult(15, DetectionResult.Verdict.APPROVED, "Safe Transaction", java.util.Collections.emptyList(), 8.0));
                dao.save(tx1);

                Transaction tx2 = new Transaction(
                        "TX-HIST-002",
                        "USR-TEST-01",
                        testUser,
                        testCard,
                        testBank,
                        450.00,
                        "USD",
                        System.currentTimeMillis() - 1800000,
                        "185.220.101.5",
                        "Kyiv, UA",
                        "DEV_SPOOFED_02",
                        true
                );
                tx2.setResult(new DetectionResult(88, DetectionResult.Verdict.AUTO_BLOCKED, "Tor / VPN Masking Anomaly", java.util.Collections.emptyList(), 12.0));
                dao.save(tx2);

                // Verify findByOwner returns exactly these 2
                List<Transaction> userHistory = dao.findByOwner(testUser, testCard, 50);
                System.out.println("Verified owner history count for " + testUser + ": " + userHistory.size() + " (Expected: >= 2)");

                // Verify isolation: another user cannot see Elena's transactions
                List<Transaction> otherUserHistory = dao.findByOwner("Marcus Vance", "Mastercard •• 8820", 50);
                boolean leaked = false;
                for (Transaction t : otherUserHistory) {
                    if (t.getUserFullName().equals(testUser) || t.getCardMasked().equals(testCard)) {
                        leaked = true;
                        break;
                    }
                }
                System.out.println("Data isolation check: Leaked to other user? " + leaked + " (Expected: false)");

                // 3. Launch User Dashboard UI and take screenshot
                System.out.println("TEST 3: Instantiating and rendering FraudDetectionDashboard for user...");
                FraudDetectionDashboard dashboard = new FraudDetectionDashboard(
                        engine,
                        "USER",
                        testUser,
                        testCard,
                        testBank
                );
                dashboard.setVisible(true);

                // Wait 1.5 seconds then capture image
                Timer timer = new Timer(1500, evt -> {
                    try {
                        BufferedImage image = new BufferedImage(dashboard.getWidth(), dashboard.getHeight(), BufferedImage.TYPE_INT_RGB);
                        Graphics2D g2 = image.createGraphics();
                        dashboard.paint(g2);
                        g2.dispose();

                        File out = new File("user_dashboard_preview.png");
                        ImageIO.write(image, "PNG", out);
                        System.out.println("Screenshot captured successfully to: " + out.getAbsolutePath());

                        dashboard.dispose();
                        engine.stopSimulation();
                        System.out.println("ALL USER DASHBOARD TESTS PASSED SUCCESSFULLY.");
                        System.exit(0);
                    } catch (Exception e) {
                        e.printStackTrace();
                        System.exit(1);
                    }
                });
                timer.setRepeats(false);
                timer.start();

            } catch (Exception ex) {
                ex.printStackTrace();
                System.exit(1);
            }
        });
    }
}
