package com.sentinel.dao;

import com.sentinel.db.DatabaseConnectionFactory;
import com.sentinel.exception.DatabaseException;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;

/**
 * Data Access Object for persisting and querying analyst audit log events.
 * Uses existing SQLite audit_logs table schema without schema modifications.
 */
public class AuditLogDAO {

    public static final int MAX_NOTES_LENGTH = 500;

    private final DatabaseConnectionFactory connectionFactory;

    public AuditLogDAO() {
        this.connectionFactory = DatabaseConnectionFactory.getInstance();
    }

    public static class AuditLogEntry {
        private final int logId;
        private final String txId;
        private final String analystName;
        private final String actionTaken;
        private final long timestamp;

        public AuditLogEntry(int logId, String txId, String analystName, String actionTaken, long timestamp) {
            this.logId = logId;
            this.txId = txId;
            this.analystName = analystName;
            this.actionTaken = actionTaken;
            this.timestamp = timestamp;
        }

        public int getLogId() { return logId; }
        public String getTxId() { return txId; }
        public String getAnalystName() { return analystName; }
        public String getActionTaken() { return actionTaken; }
        public long getTimestamp() { return timestamp; }
    }

    /**
     * Persist an audit log record into audit_logs table.
     * Sanitizes and bounds the rationale/action description within MAX_NOTES_LENGTH.
     */
    public void insertAuditLog(String txId, String analystName, String action, String notes, long timestamp) throws DatabaseException {
        if (txId == null || txId.trim().isEmpty()) {
            throw new DatabaseException("Transaction ID cannot be null or empty for audit log");
        }
        String cleanAnalyst = (analystName != null && !analystName.trim().isEmpty()) ? analystName.trim() : "ADMIN";
        String cleanAction = (action != null && !action.trim().isEmpty()) ? action.trim() : "INVESTIGATION_UPDATE";
        
        String cleanNotes = notes != null ? notes.trim() : "";
        if (cleanNotes.length() > MAX_NOTES_LENGTH) {
            cleanNotes = cleanNotes.substring(0, MAX_NOTES_LENGTH);
        }

        String actionPayload = cleanNotes.isEmpty()
                ? cleanAction
                : cleanAction + " | Rationale: " + cleanNotes;

        if (actionPayload.length() > 600) {
            actionPayload = actionPayload.substring(0, 600);
        }

        String sql = "INSERT INTO audit_logs (tx_id, analyst_name, action_taken, timestamp) VALUES (?, ?, ?, ?)";

        try (Connection conn = connectionFactory.getConnection();
             PreparedStatement ps = conn.prepareStatement(sql)) {

            ps.setString(1, txId);
            ps.setString(2, cleanAnalyst);
            ps.setString(3, actionPayload);
            ps.setLong(4, timestamp > 0 ? timestamp : System.currentTimeMillis());

            ps.executeUpdate();

        } catch (SQLException e) {
            throw new DatabaseException("Failed to persist audit log entry for [" + txId + "]", e);
        }
    }

    /**
     * Fetch recent audit log entries for a specific transaction.
     */
    public List<AuditLogEntry> findByTransactionId(String txId) throws DatabaseException {
        String sql = "SELECT log_id, tx_id, analyst_name, action_taken, timestamp FROM audit_logs WHERE tx_id = ? ORDER BY timestamp DESC";
        List<AuditLogEntry> list = new ArrayList<>();

        try (Connection conn = connectionFactory.getConnection();
             PreparedStatement ps = conn.prepareStatement(sql)) {

            ps.setString(1, txId != null ? txId : "");

            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    list.add(new AuditLogEntry(
                            rs.getInt("log_id"),
                            rs.getString("tx_id"),
                            rs.getString("analyst_name"),
                            rs.getString("action_taken"),
                            rs.getLong("timestamp")
                    ));
                }
            }
            return list;

        } catch (SQLException e) {
            throw new DatabaseException("Failed to query audit logs for transaction [" + txId + "]", e);
        }
    }
}
