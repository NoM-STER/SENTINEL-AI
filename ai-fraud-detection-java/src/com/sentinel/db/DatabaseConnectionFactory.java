package com.sentinel.db;

import com.sentinel.exception.DatabaseException;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.sql.Statement;

/**
 * Singleton database connection factory managing JDBC connectivity and SQLite schema initialization.
 */
public class DatabaseConnectionFactory {

    private static final String DEFAULT_DB_URL = "jdbc:sqlite:sentinel_fraud.db";
    private static DatabaseConnectionFactory instance;
    private final String dbUrl;

    private DatabaseConnectionFactory(String dbUrl) {
        this.dbUrl = dbUrl != null ? dbUrl : DEFAULT_DB_URL;
        loadDriver();
        initializeDatabase();
    }

    public static synchronized DatabaseConnectionFactory getInstance() {
        if (instance == null) {
            instance = new DatabaseConnectionFactory(DEFAULT_DB_URL);
        }
        return instance;
    }

    public static synchronized void configure(String customUrl) {
        instance = new DatabaseConnectionFactory(customUrl);
    }

    private void loadDriver() {
        try {
            Class.forName("org.sqlite.JDBC");
        } catch (ClassNotFoundException e) {
            System.err.println("WARNING: SQLite JDBC driver not on classpath. Falling back to in-memory mode or check lib/sqlite-jdbc.jar.");
        }
    }

    /**
     * Obtains a raw JDBC Connection.
     */
    public Connection getConnection() throws DatabaseException {
        try {
            Connection conn = DriverManager.getConnection(dbUrl);
            conn.setAutoCommit(true);
            return conn;
        } catch (SQLException e) {
            throw new DatabaseException("Failed to establish JDBC database connection to: " + dbUrl, e);
        }
    }

    /**
     * Creates application tables automatically on first startup.
     */
    public void initializeDatabase() {
        String createTransactionsTable = 
                "CREATE TABLE IF NOT EXISTS transactions (" +
                "  tx_id TEXT PRIMARY KEY," +
                "  user_id TEXT NOT NULL," +
                "  user_name TEXT NOT NULL," +
                "  card_masked TEXT NOT NULL," +
                "  amount REAL NOT NULL," +
                "  currency TEXT NOT NULL," +
                "  tx_timestamp INTEGER NOT NULL," +
                "  ip_address TEXT NOT NULL," +
                "  location TEXT NOT NULL," +
                "  device_hash TEXT NOT NULL," +
                "  is_vpn_tor INTEGER NOT NULL," +
                "  bank TEXT DEFAULT 'Chase'," +
                "  risk_score INTEGER," +
                "  verdict TEXT," +
                "  dominant_threat TEXT," +
                "  analyst_status TEXT DEFAULT 'PENDING'" +
                ");";

        String createUserProfilesTable =
                "CREATE TABLE IF NOT EXISTS user_profiles (" +
                "  user_id TEXT PRIMARY KEY," +
                "  full_name TEXT NOT NULL," +
                "  primary_location TEXT," +
                "  trusted_device TEXT," +
                "  avg_amount REAL DEFAULT 50.0," +
                "  std_dev REAL DEFAULT 20.0," +
                "  tx_count INTEGER DEFAULT 1," +
                "  chargeback_count INTEGER DEFAULT 0," +
                "  is_blacklisted INTEGER DEFAULT 0," +
                "  last_seen_timestamp INTEGER," +
                "  last_seen_location TEXT" +
                ");";

        String createAuditTable =
                "CREATE TABLE IF NOT EXISTS audit_logs (" +
                "  log_id INTEGER PRIMARY KEY AUTOINCREMENT," +
                "  tx_id TEXT NOT NULL," +
                "  analyst_name TEXT NOT NULL," +
                "  action_taken TEXT NOT NULL," +
                "  timestamp INTEGER NOT NULL" +
                ");";

        String createConfigTable =
                "CREATE TABLE IF NOT EXISTS system_configurations (" +
                "  config_key TEXT PRIMARY KEY," +
                "  block_threshold INTEGER," +
                "  challenge_threshold INTEGER," +
                "  velocity_limit INTEGER," +
                "  max_amount REAL," +
                "  tor_block INTEGER," +
                "  model_version TEXT" +
                ");";

        String createBatchIngestionTable =
                "CREATE TABLE IF NOT EXISTS batch_ingestion_records (" +
                "  batch_id TEXT PRIMARY KEY," +
                "  file_name TEXT NOT NULL," +
                "  file_checksum_sha256 TEXT NOT NULL UNIQUE," +
                "  source TEXT NOT NULL," +
                "  ingestion_timestamp INTEGER NOT NULL," +
                "  status TEXT NOT NULL," +
                "  total_rows INTEGER NOT NULL," +
                "  accepted_events INTEGER NOT NULL," +
                "  duplicate_events INTEGER NOT NULL," +
                "  rejected_rows INTEGER NOT NULL," +
                "  unmatched_events INTEGER NOT NULL," +
                "  ambiguous_matches INTEGER NOT NULL," +
                "  resolved_matches INTEGER NOT NULL," +
                "  error_summary TEXT" +
                ");";

        String createDisputeEventsTable =
                "CREATE TABLE IF NOT EXISTS dispute_events (" +
                "  event_id TEXT PRIMARY KEY," +
                "  source TEXT NOT NULL," +
                "  source_event_id TEXT NOT NULL," +
                "  matched_tx_id TEXT," +
                "  matching_status TEXT NOT NULL," +
                "  candidate_tx_ids TEXT," +
                "  dispute_amount REAL NOT NULL," +
                "  currency TEXT NOT NULL," +
                "  reason_code TEXT NOT NULL," +
                "  event_timestamp INTEGER NOT NULL," +
                "  ingestion_timestamp INTEGER NOT NULL," +
                "  outcome_status TEXT NOT NULL," +
                "  batch_id TEXT REFERENCES batch_ingestion_records(batch_id)," +
                "  resolution_metadata TEXT," +
                "  FOREIGN KEY(matched_tx_id) REFERENCES transactions(tx_id)," +
                "  UNIQUE(source, source_event_id)" +
                ");";

        String createLifecycleHistoryTable =
                "CREATE TABLE IF NOT EXISTS label_lifecycle_history (" +
                "  history_id INTEGER PRIMARY KEY AUTOINCREMENT," +
                "  tx_id TEXT NOT NULL," +
                "  previous_state TEXT," +
                "  new_state TEXT NOT NULL," +
                "  numeric_label INTEGER," +
                "  transition_reason TEXT NOT NULL," +
                "  provenance_source TEXT NOT NULL," +
                "  evidence_event_id TEXT," +
                "  actor TEXT NOT NULL," +
                "  transition_timestamp INTEGER NOT NULL," +
                "  FOREIGN KEY(tx_id) REFERENCES transactions(tx_id)," +
                "  FOREIGN KEY(evidence_event_id) REFERENCES dispute_events(event_id)" +
                ");";

        String createAuditSamplingTable =
                "CREATE TABLE IF NOT EXISTS audit_sampling_records (" +
                "  sampling_id INTEGER PRIMARY KEY AUTOINCREMENT," +
                "  tx_id TEXT NOT NULL UNIQUE," +
                "  sampling_stratum TEXT NOT NULL," +
                "  configured_probability REAL NOT NULL," +
                "  random_selection_outcome INTEGER NOT NULL," +
                "  random_draw_value REAL NOT NULL," +
                "  inverse_probability_weight REAL NOT NULL," +
                "  selection_timestamp INTEGER NOT NULL," +
                "  audit_review_status TEXT DEFAULT 'PENDING'," +
                "  FOREIGN KEY(tx_id) REFERENCES transactions(tx_id)" +
                ");";

        String createTransactionLabelsTable =
                "CREATE TABLE IF NOT EXISTS transaction_labels (" +
                "  tx_id TEXT PRIMARY KEY," +
                "  current_state TEXT NOT NULL," +
                "  numeric_label INTEGER," +
                "  provenance_source TEXT NOT NULL," +
                "  evidence_event_id TEXT," +
                "  last_updated_timestamp INTEGER NOT NULL," +
                "  is_audit_sample INTEGER DEFAULT 0," +
                "  inclusion_probability REAL DEFAULT 0.0," +
                "  inverse_probability_weight REAL DEFAULT 1.0," +
                "  FOREIGN KEY(tx_id) REFERENCES transactions(tx_id)," +
                "  FOREIGN KEY(evidence_event_id) REFERENCES dispute_events(event_id)" +
                ");";

        try (Connection conn = getConnection(); Statement stmt = conn.createStatement()) {
            stmt.execute(createTransactionsTable);
            stmt.execute(createUserProfilesTable);
            stmt.execute(createAuditTable);
            stmt.execute(createConfigTable);
            stmt.execute(createBatchIngestionTable);
            stmt.execute(createDisputeEventsTable);
            stmt.execute(createLifecycleHistoryTable);
            stmt.execute(createAuditSamplingTable);
            stmt.execute(createTransactionLabelsTable);
            seedInitialProfiles(conn);
        } catch (Exception e) {
            System.err.println("Database bootstrap notice: " + e.getMessage());
        }
    }

    private void seedInitialProfiles(Connection conn) {
        String seedSQL = 
            "INSERT OR IGNORE INTO user_profiles VALUES " +
            "('USR-101', 'Alexandre V.', 'London, UK', 'DEV_MACBOOK_PRO_9', 420.0, 80.0, 14, 0, 0, 1600000000000, 'London, UK'), " +
            "('USR-102', 'Sarah Jenkins', 'Austin, US', 'DEV_IPHONE_15_PRO', 45.0, 15.0, 48, 0, 0, 1600000000000, 'Austin, US'), " +
            "('USR-103', 'Liam O''Connor', 'Dublin, IE', 'DEV_IPAD_AIR_2', 120.0, 40.0, 8, 0, 0, 1600000000000, 'Dublin, IE'), " +
            "('USR-BAD', 'Botnet Cluster Alpha', 'Unknown', 'DEV_SPOOFED_EMULATOR_01', 5000.0, 200.0, 0, 3, 1, 1600000000000, 'Tor Exit Node');";

        try (Statement stmt = conn.createStatement()) {
            stmt.execute(seedSQL);
        } catch (SQLException ignored) {
            // Seed already present
        }
    }
}
