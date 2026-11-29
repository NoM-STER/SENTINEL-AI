package com.sentinel.test;

import com.sentinel.dao.TransactionDAO;
import com.sentinel.model.DetectionResult;
import com.sentinel.model.Transaction;
import com.sentinel.service.FraudDetectionEngine;
import com.sentinel.ui.FraudDetectionDashboard;

import javax.swing.*;
import javax.swing.table.DefaultTableModel;
import java.awt.*;
import java.lang.reflect.Field;
import java.util.List;

public class SingleSourceOfTruthTest {

    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> {
            try {
                System.out.println("=== SINGLE SOURCE OF TRUTH VERIFICATION TEST ===");
                FraudDetectionEngine engine = new FraudDetectionEngine();
                TransactionDAO dao = engine.getTransactionDAO();

                String testUser = "StressTestUser_" + System.currentTimeMillis();
                String testCard = "Visa •• 4912";
                String testBank = "Chase";

                System.out.println("[TEST 1] Instantiating User Dashboard for " + testUser + "...");
                FraudDetectionDashboard dashboard = new FraudDetectionDashboard(
                        engine,
                        "USER",
                        testUser,
                        testCard,
                        testBank
                );

                Field modelField = FraudDetectionDashboard.class.getDeclaredField("userAlertsTableModel");
                modelField.setAccessible(true);
                DefaultTableModel tableModel = (DefaultTableModel) modelField.get(dashboard);

                int initialRowCount = tableModel.getRowCount();
                System.out.println("Initial table rows: " + initialRowCount + " (Expected: 0 for fresh user)");

                // Pre-count database records
                List<Transaction> preDbRecords = dao.findByOwner(testUser, testCard, 100);
                int preDbCount = preDbRecords.size();

                // Submit 1 transaction directly through engine (identical to processTransactionSync called in submit)
                System.out.println("[TEST 2] Processing 1 user transaction via processTransactionSync...");
                String txId = "TX-USR-" + (1000 + (int)(Math.random() * 9000));
                Transaction userTx = new Transaction(
                        txId,
                        "USR-TEST-01",
                        testUser,
                        testCard,
                        testBank,
                        18900000000000.0,
                        "USD",
                        System.currentTimeMillis(),
                        "192.168.1.100",
                        "London, UK (Home)",
                        "DEV_TRUSTED_SESSION",
                        false
                );

                DetectionResult result = engine.processTransactionSync(userTx);
                System.out.println("Transaction evaluated: ID=" + txId + ", Verdict=" + result.getVerdict());

                // Wait 500ms to allow SwingUtilities.invokeLater in onTransactionProcessed to complete
                Timer timer = new Timer(500, evt -> {
                    try {
                        int postRowCount = tableModel.getRowCount();
                        System.out.println("Post-submission table rows: " + postRowCount);

                        int rowsAdded = postRowCount - initialRowCount;
                        System.out.println("Rows added to UI table: " + rowsAdded);
                        if (rowsAdded != 1) {
                            throw new IllegalStateException("FAILURE: Expected exactly 1 UI row added, but found " + rowsAdded);
                        }

                        List<Transaction> postDbRecords = dao.findByOwner(testUser, testCard, 100);
                        int postDbCount = postDbRecords.size();
                        int dbRecordsAdded = postDbCount - preDbCount;
                        System.out.println("Records added to SQLite DB: " + dbRecordsAdded);
                        if (dbRecordsAdded != 1) {
                            throw new IllegalStateException("FAILURE: Expected exactly 1 DB record added, but found " + dbRecordsAdded);
                        }

                        String verdictStr = (String) tableModel.getValueAt(0, 0);
                        String amountStr = (String) tableModel.getValueAt(0, 1);
                        String threatStr = (String) tableModel.getValueAt(0, 3);
                        System.out.println("Rendered UI Row: Verdict=" + verdictStr + " | Amount=" + amountStr + " | Threat=" + threatStr);

                        dashboard.dispose();
                        engine.stopSimulation();

                        System.out.println("\n✔ SUCCESS: Exactly 1 UI row and 1 DB record produced per submission.");
                        System.out.println("=== SINGLE SOURCE OF TRUTH TEST PASSED ===");
                        System.exit(0);

                    } catch (Exception ex) {
                        System.err.println("ASSERTION FAILED: " + ex.getMessage());
                        ex.printStackTrace();
                        System.exit(1);
                    }
                });
                timer.setRepeats(false);
                timer.start();

            } catch (Exception ex) {
                System.err.println("SETUP FAILED: " + ex.getMessage());
                ex.printStackTrace();
                System.exit(1);
            }
        });
    }
}
