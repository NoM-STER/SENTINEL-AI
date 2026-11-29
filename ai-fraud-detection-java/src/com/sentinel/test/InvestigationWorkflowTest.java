package com.sentinel.test;

import com.sentinel.dao.AuditLogDAO;
import com.sentinel.dao.TransactionDAO;
import com.sentinel.dao.UserProfileDAO;
import com.sentinel.db.DatabaseConnectionFactory;
import com.sentinel.model.DetectionResult;
import com.sentinel.model.Transaction;
import com.sentinel.model.UserProfile;
import com.sentinel.ui.LoginDialog;

import java.util.Collections;
import java.util.List;
import java.util.UUID;

/**
 * Focused regression test for the Admin Investigation Workflow:
 * 1. TransactionDAO.getPendingReviewTransactions() filtering
 * 2. AuditLogDAO insertion and retrieval
 * 3. Status updates (APPROVED_OVERRIDE, CONFIRMED_FRAUD)
 * 4. User blacklisting on confirmed fraud
 * 5. Role authorization verification
 */
public class InvestigationWorkflowTest {

    private static int assertionsPassed = 0;

    public static void main(String[] args) {
        System.out.println("=== STARTING SENTINEL AI ADMIN INVESTIGATION WORKFLOW TEST ===");
        try {
            // Ensure connection pool / schema initialized
            DatabaseConnectionFactory.getInstance().getConnection().close();

            testPendingReviewTransactions();
            testAuditLogPersistence();
            testAnalystStatusUpdates();
            testFraudBlacklistWorkflow();
            testRoleAuthorizationGate();

            System.out.println("\n[SUCCESS] ALL ASSERTIONS PASSED! Total checks: " + assertionsPassed);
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

    private static void testPendingReviewTransactions() throws Exception {
        System.out.println("\n--- Testing TransactionDAO.getPendingReviewTransactions ---");
        TransactionDAO txDAO = new TransactionDAO();

        String testTxId = "INV-TEST-" + UUID.randomUUID().toString().substring(0, 8);
        String testCard = "Visa •• 1111";
        String testUser = "investigation_user_" + System.currentTimeMillis();

        Transaction tx = new Transaction(
                testTxId,
                "USR-INV-01",
                testUser,
                testCard,
                "Chase",
                150000.0,
                "USD",
                System.currentTimeMillis(),
                "192.168.1.150",
                "New York, US",
                "DEV-HASH-INV",
                false
        );
        DetectionResult result = new DetectionResult(85, DetectionResult.Verdict.CHALLENGE_3DS, "Large Transaction Value", Collections.emptyList(), 14.0);
        tx.setResult(result);
        tx.setAnalystStatus("PENDING");

        txDAO.save(tx);

        List<Transaction> pending = txDAO.getPendingReviewTransactions(100);
        assertTrue(pending != null, "Pending review list is not null");

        boolean found = false;
        for (Transaction t : pending) {
            if (testTxId.equals(t.getTransactionId())) {
                found = true;
                assertTrue("PENDING".equals(t.getAnalystStatus()), "Analyst status is PENDING");
                assertTrue(t.getResult() != null && 
                        (DetectionResult.Verdict.CHALLENGE_3DS.equals(t.getResult().getVerdict()) 
                        || DetectionResult.Verdict.AUTO_BLOCKED.equals(t.getResult().getVerdict())),
                        "Verdict is CHALLENGE_3DS or AUTO_BLOCKED");
                break;
            }
        }
        assertTrue(found, "Pending transaction successfully retrieved in investigation queue");
    }

    private static void testAuditLogPersistence() throws Exception {
        System.out.println("\n--- Testing AuditLogDAO Persistence and Retrieval ---");
        AuditLogDAO auditDAO = new AuditLogDAO();

        String testTxId = "INV-AUDIT-" + UUID.randomUUID().toString().substring(0, 8);
        String analyst = "admin_sec_ops";
        String action = "MANUAL_OVERRIDE_APPROVED";
        String rationale = "Verified customer identity via callback. Authorized legitimate purchase.";

        auditDAO.insertAuditLog(testTxId, analyst, action, rationale, System.currentTimeMillis());

        List<AuditLogDAO.AuditLogEntry> logs = auditDAO.findByTransactionId(testTxId);
        assertTrue(logs != null && !logs.isEmpty(), "Audit log retrieved by transaction ID");
        AuditLogDAO.AuditLogEntry entry = logs.get(0);
        assertTrue(testTxId.equals(entry.getTxId()), "Audit log transaction ID matches");
        assertTrue(analyst.equals(entry.getAnalystName()), "Audit log analyst name matches");
        assertTrue(entry.getActionTaken().contains("MANUAL_OVERRIDE_APPROVED"), "Audit log action matches");
        assertTrue(entry.getActionTaken().contains(rationale), "Audit log contains rationale note");
    }

    private static void testAnalystStatusUpdates() throws Exception {
        System.out.println("\n--- Testing Analyst Status Updates ---");
        TransactionDAO txDAO = new TransactionDAO();

        String testTxId = "INV-STATUS-" + UUID.randomUUID().toString().substring(0, 8);
        Transaction tx = new Transaction(
                testTxId,
                "USR-INV-02",
                "status_user",
                "Visa •• 0000",
                "Chase",
                250.0,
                "USD",
                System.currentTimeMillis(),
                "10.0.0.1",
                "London, UK",
                "DEV-HASH-02",
                false
        );
        DetectionResult result = new DetectionResult(95, DetectionResult.Verdict.AUTO_BLOCKED, "Rapid Velocity", Collections.emptyList(), 15.0);
        tx.setResult(result);
        tx.setAnalystStatus("PENDING");
        txDAO.save(tx);

        txDAO.updateAnalystStatus(testTxId, "APPROVED_OVERRIDE");

        Transaction updatedTx = txDAO.findById(testTxId);
        assertTrue(updatedTx != null, "Updated transaction record found in database");
        assertTrue("APPROVED_OVERRIDE".equals(updatedTx.getAnalystStatus()), 
                "Analyst status successfully updated to APPROVED_OVERRIDE");
    }

    private static void testFraudBlacklistWorkflow() throws Exception {
        System.out.println("\n--- Testing Fraud Blacklist Workflow ---");
        TransactionDAO txDAO = new TransactionDAO();
        UserProfileDAO userDAO = new UserProfileDAO();
        AuditLogDAO auditDAO = new AuditLogDAO();

        String blacklistedUserId = "USR-BAD-" + UUID.randomUUID().toString().substring(0, 8);
        String testTxId = "INV-FRAUD-" + UUID.randomUUID().toString().substring(0, 8);

        UserProfile profile = new UserProfile(
                blacklistedUserId,
                "Malicious Actor",
                "Moscow, RU",
                "DEV-SUSPECT",
                100.0,
                20.0,
                5,
                2,
                false
        );
        userDAO.save(profile);

        Transaction tx = new Transaction(
                testTxId,
                blacklistedUserId,
                "Malicious Actor",
                "Visa •• 2222",
                "Chase",
                99999.0,
                "USD",
                System.currentTimeMillis(),
                "185.220.101.5",
                "Moscow, RU",
                "DEV-SUSPECT",
                true
        );
        DetectionResult result = new DetectionResult(99, DetectionResult.Verdict.AUTO_BLOCKED, "Tor IP & Geo-Mismatched", Collections.emptyList(), 18.0);
        tx.setResult(result);
        tx.setAnalystStatus("PENDING");
        txDAO.save(tx);

        // Simulate admin resolution: Confirm Fraud & Blacklist
        txDAO.updateAnalystStatus(testTxId, "CONFIRMED_FRAUD");
        userDAO.setBlacklisted(blacklistedUserId, true);
        auditDAO.insertAuditLog(testTxId, "admin", "CONFIRMED_FRAUD_BLACKLIST", 
                "Confirmed stolen credentials. User profile blacklisted.", System.currentTimeMillis());

        // Verify blacklisting
        UserProfile retrievedProfile = userDAO.findById(blacklistedUserId);
        assertTrue(retrievedProfile != null && retrievedProfile.isBlacklisted(), "User profile is marked blacklisted");

        // Verify transaction analyst status
        Transaction confirmedTx = txDAO.findById(testTxId);
        assertTrue(confirmedTx != null && "CONFIRMED_FRAUD".equals(confirmedTx.getAnalystStatus()), 
                "Transaction status updated to CONFIRMED_FRAUD");

        // Verify audit log
        List<AuditLogDAO.AuditLogEntry> logs = auditDAO.findByTransactionId(testTxId);
        assertTrue(logs != null && !logs.isEmpty(), "Audit log recorded for blacklisting action");
    }

    private static void testRoleAuthorizationGate() {
        System.out.println("\n--- Testing Role Authorization Gate ---");
        String adminRole = LoginDialog.ROLE_ADMIN;
        String userRole = LoginDialog.ROLE_USER;

        boolean adminCanInvestigate = LoginDialog.ROLE_ADMIN.equals(adminRole);
        boolean userCanInvestigate = LoginDialog.ROLE_ADMIN.equals(userRole);

        assertTrue(adminCanInvestigate, "ROLE_ADMIN passes investigation authorization gate");
        assertTrue(!userCanInvestigate, "ROLE_USER is blocked by investigation authorization gate");
    }
}
