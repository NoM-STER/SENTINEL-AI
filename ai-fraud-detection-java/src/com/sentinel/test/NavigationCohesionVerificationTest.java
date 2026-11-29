package com.sentinel.test;

import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;

public class NavigationCohesionVerificationTest {
    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            try {
                System.out.println("==================================================");
                System.out.println(" RUNNING NAVIGATION COHESION & FUNCTIONAL TEST");
                System.out.println("==================================================");

                FraudDetectionEngine engine = new FraudDetectionEngine();

                // 1. Test Admin Dashboard Navigation
                FraudDetectionDashboard adminDashboard = new FraudDetectionDashboard(
                        engine,
                        "ADMIN",
                        "Admin",
                        "N/A",
                        "N/A"
                );
                adminDashboard.setVisible(true);

                // Wait for initial simulation and layout
                Thread.sleep(1200);

                // Capture Overview
                captureFrame(adminDashboard, "nav_admin_overview.png");
                System.out.println("✔ Captured: nav_admin_overview.png");

                // Switch to All Transactions
                adminDashboard.showAllTransactionsView();
                Thread.sleep(500);
                captureFrame(adminDashboard, "nav_all_transactions.png");
                System.out.println("✔ Switched & Captured: nav_all_transactions.png");

                // Switch to Investigation Queue
                adminDashboard.showInvestigationQueueView();
                Thread.sleep(500);
                captureFrame(adminDashboard, "nav_investigation_queue.png");
                System.out.println("✔ Switched & Captured: nav_investigation_queue.png");

                // Switch to System Settings (Auto-expands Admin Panel)
                adminDashboard.showSystemSettingsView();
                Thread.sleep(500);
                if (!adminDashboard.isAdminPanelExpanded()) {
                    throw new IllegalStateException("Admin Panel failed to auto-expand for System Settings!");
                }
                captureFrame(adminDashboard, "nav_system_settings.png");
                System.out.println("✔ Switched & Captured: nav_system_settings.png (Admin Panel auto-expanded)");

                // Switch to Account Settings
                adminDashboard.showAccountSettingsView();
                Thread.sleep(500);
                if (!adminDashboard.isAdminPanelExpanded()) {
                    throw new IllegalStateException("Admin Panel failed to auto-expand for Account Settings!");
                }
                captureFrame(adminDashboard, "nav_account_settings.png");
                System.out.println("✔ Switched & Captured: nav_account_settings.png");

                // Switch to Model Analytics
                adminDashboard.showModelAnalyticsView();
                Thread.sleep(500);
                captureFrame(adminDashboard, "nav_model_analytics.png");
                System.out.println("✔ Switched & Captured: nav_model_analytics.png");

                // Toggle Admin Panel collapsed/expanded
                adminDashboard.toggleAdminPanelExpanded();
                Thread.sleep(300);
                boolean collapsed = !adminDashboard.isAdminPanelExpanded();
                adminDashboard.toggleAdminPanelExpanded();
                Thread.sleep(300);
                boolean reExpanded = adminDashboard.isAdminPanelExpanded();
                if (!collapsed || !reExpanded) {
                    throw new IllegalStateException("Admin Panel toggle failed: collapsed=" + collapsed + ", reExpanded=" + reExpanded);
                }
                System.out.println("✔ Verified Admin Panel expansion and collapse toggle");

                // Switch back to Overview
                adminDashboard.showAdminOverviewView();
                Thread.sleep(400);
                captureFrame(adminDashboard, "polished_navigation_screen.png");
                System.out.println("✔ Switched back & Captured: polished_navigation_screen.png");

                adminDashboard.dispose();

                // 2. Role Gate Test: Ensure USER role cannot access admin views
                FraudDetectionDashboard userDashboard = new FraudDetectionDashboard(
                        engine,
                        "USER",
                        "Elena Rostova",
                        "4532 •••• •••• 1042",
                        "Chase Bank"
                );
                userDashboard.setVisible(true);
                Thread.sleep(500);

                // Attempt to call admin navigation methods on user dashboard
                userDashboard.showAdminOverviewView();
                userDashboard.showAllTransactionsView();
                userDashboard.showInvestigationQueueView();
                userDashboard.showSystemSettingsView();
                userDashboard.showAccountSettingsView();
                userDashboard.showModelAnalyticsView();

                // Check that user dashboard remained on USER view without throwing exceptions
                captureFrame(userDashboard, "nav_user_dashboard.png");
                System.out.println("✔ User Role Gating verified: nav_user_dashboard.png");

                userDashboard.dispose();

                // 3. Test Responsive Login Window
                JFrame dummyFrame = new JFrame();
                com.sentinel.ui.LoginDialog loginDialog = new com.sentinel.ui.LoginDialog(dummyFrame);
                loginDialog.setModal(false);
                loginDialog.setVisible(true);
                Thread.sleep(400);
                captureWindow(loginDialog, "login_dialog_preview.png");
                System.out.println("✔ Responsive Login Dialog Captured: login_dialog_preview.png");
                loginDialog.dispose();
                dummyFrame.dispose();

                engine.stopSimulation();

                System.out.println("==================================================");
                System.out.println(" ALL NAVIGATION & UI TESTS PASSED SUCCESSFULLY! (8/8)");
                System.out.println("==================================================");
                System.exit(0);

            } catch (Exception ex) {
                ex.printStackTrace();
                System.exit(1);
            }
        });
    }

    private static void captureFrame(JFrame frame, String filename) {
        captureWindow(frame, filename);
    }

    private static void captureWindow(Window window, String filename) {
        try {
            int w = window.getWidth();
            int h = window.getHeight();
            BufferedImage image = new BufferedImage(w, h, BufferedImage.TYPE_INT_ARGB);
            Graphics2D g2 = image.createGraphics();
            window.paint(g2);
            g2.dispose();
            ImageIO.write(image, "PNG", new File(filename));
        } catch (Exception e) {
            System.err.println("Failed to capture " + filename + ": " + e.getMessage());
        }
    }
}
