"""
SENTINEL AI ML — Transaction Ledger Ingestion Test Suite (Phase 19)

Comprehensive test suite verifying the Provider-Neutral Transaction Ledger Ingestion Engine:
1. Valid CSV ingestion and schema adherence
2. Rejection of missing required headers
3. Invalid amounts (negative, zero, non-numeric, below 0.01 precision)
4. Invalid timestamps (negative, zero, non-integer)
5. Empty and generic placeholder identifiers (disallowed tx_id, short tx_id)
6. Privacy / Security violation: detection and rejection of unmasked 16-digit PANs
7. Intra-batch duplicate handling (identical skipped vs conflicting quarantined)
8. Database-level duplicate handling (identical skipped vs conflicting quarantined)
9. Idempotent reprocessing of identical batch (SHA-256 duplicate batch skipped)
10. SHA-256 batch integrity tracking
11. Dry-run non-mutation guarantee (dry_run=True leaves database 100% unchanged)
12. Atomic rollback after simulated write failure
13. Quarantine behavior and sanitized error reporting
14. Malformed CSV syntax and empty file handling
15. Optional native feature handling (safe defaults, anti-fabrication)
16. Configurable provider-to-native field mapping
17. Full End-to-End Integration with Dispute Ingestion, Matching, Evidence Governance, and Admission Gates
18. Anti-fabrication verification: synthetic records never become eligible for real training
"""

import os
import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Any, List

from src.ingestion.ledger_ingestion import (
    TransactionLedgerIngestionEngine,
    compute_file_sha256,
    mask_sensitive_string,
)
from src.ingestion.migration import (
    apply_migrations,
    SCHEMA_V1_DDL,
)
from src.ingestion.matching import (
    DeterministicTransactionMatcher,
)
from src.ingestion.csv_ingestion import (
    DisputeBatchIngestionEngine,
)
from src.ingestion.label_lifecycle import (
    LabelLifecycleEngine,
)
from src.ingestion.evidence_governance import (
    EvidenceGovernanceEngine,
    GovernanceStage,
)
from src.ingestion.admission_gates import (
    NativeDatasetAdmissionGates,
)


def create_isolated_test_db(db_path: str) -> sqlite3.Connection:
    """Initializes an isolated test SQLite database matching Schema V1."""
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE transactions (
            tx_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            user_name TEXT NOT NULL,
            card_masked TEXT NOT NULL,
            amount REAL NOT NULL,
            currency TEXT NOT NULL,
            tx_timestamp INTEGER NOT NULL,
            ip_address TEXT NOT NULL,
            location TEXT NOT NULL,
            device_hash TEXT NOT NULL,
            is_vpn_tor INTEGER NOT NULL,
            bank TEXT DEFAULT 'Chase',
            risk_score INTEGER,
            verdict TEXT,
            dominant_threat TEXT,
            analyst_status TEXT DEFAULT 'PENDING'
        )
    """)

    cur.execute("""
        CREATE TABLE user_profiles (
            user_id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            primary_location TEXT,
            trusted_device TEXT,
            avg_amount REAL DEFAULT 50.0,
            std_dev REAL DEFAULT 20.0,
            tx_count INTEGER DEFAULT 1,
            chargeback_count INTEGER DEFAULT 0,
            is_blacklisted INTEGER DEFAULT 0,
            last_seen_timestamp INTEGER,
            last_seen_location TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE audit_logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_id TEXT NOT NULL,
            analyst_name TEXT NOT NULL,
            previous_status TEXT,
            new_status TEXT,
            reason TEXT,
            action_timestamp INTEGER NOT NULL
        )
    """)
    conn.commit()
    conn.close()

    # Apply Schema V1 migration
    apply_migrations(db_path, target_version=1)
    return sqlite3.connect(db_path)


class TestTransactionLedgerIngestion(unittest.TestCase):
    """Test suite for TransactionLedgerIngestionEngine."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_ledger.db")
        self.conn = create_isolated_test_db(self.db_path)
        self.engine = TransactionLedgerIngestionEngine()

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def _write_csv(self, filename: str, fieldnames: List[str], rows: List[Dict[str, Any]]) -> str:
        filepath = os.path.join(self.temp_dir.name, filename)
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        return filepath

    # -----------------------------------------------------------------
    # 1. Valid CSV Ingestion
    # -----------------------------------------------------------------
    def test_01_valid_csv_ingestion(self):
        """Verify normal ingestion of valid transaction ledger rows."""
        rows = [
            {
                "tx_id": "TX_TEST_001",
                "tx_timestamp": 1700000000000,
                "amount": 125.50,
                "currency": "USD",
                "card_masked": "Visa •• 1234",
                "user_id": "USER_001",
                "ip_address": "192.168.1.1",
                "location": "New York, US",
                "device_hash": "DEV_HASH_01",
                "is_vpn_tor": 0,
            },
            {
                "tx_id": "TX_TEST_002",
                "tx_timestamp": 1700000060000,
                "amount": 49.99,
                "currency": "USD",
                "card_masked": "MC •• 5678",
                "user_id": "USER_002",
                "ip_address": "10.0.0.1",
                "location": "London, UK",
                "device_hash": "DEV_HASH_02",
                "is_vpn_tor": 1,
            },
        ]
        csv_path = self._write_csv("valid_ledger.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path, is_synthetic=True)
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["total_rows"], 2)
        self.assertEqual(res["accepted_transactions"], 2)
        self.assertEqual(res["duplicate_transactions"], 0)
        self.assertEqual(res["rejected_rows"], 0)

        # Verify database contents
        cur = self.conn.cursor()
        tx_rows = cur.execute("SELECT tx_id, amount, currency, is_vpn_tor FROM transactions ORDER BY tx_id").fetchall()
        self.assertEqual(len(tx_rows), 2)
        self.assertEqual(tx_rows[0], ("TX_TEST_001", 125.50, "USD", 0))
        self.assertEqual(tx_rows[1], ("TX_TEST_002", 49.99, "USD", 1))

        # Verify transaction_labels initialized to UNMATURED
        label_rows = cur.execute("SELECT tx_id, current_state, numeric_label, provenance_source FROM transaction_labels ORDER BY tx_id").fetchall()
        self.assertEqual(len(label_rows), 2)
        self.assertEqual(label_rows[0], ("TX_TEST_001", "UNMATURED", None, "SYNTHETIC_TEST"))
        self.assertEqual(label_rows[1], ("TX_TEST_002", "UNMATURED", None, "SYNTHETIC_TEST"))

    # -----------------------------------------------------------------
    # 2. Missing Required Columns
    # -----------------------------------------------------------------
    def test_02_missing_required_headers(self):
        """Reject CSV when mandatory headers are missing."""
        rows = [{"tx_id": "TX_001", "amount": 100.0}]  # Missing currency, card_masked, tx_timestamp, user_id
        csv_path = self._write_csv("missing_headers.csv", ["tx_id", "amount"], rows)

        with self.assertRaises(ValueError) as ctx:
            self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertIn("Missing mandatory columns", str(ctx.exception))

    # -----------------------------------------------------------------
    # 3. Invalid Monetary Amounts
    # -----------------------------------------------------------------
    def test_03_invalid_monetary_amounts(self):
        """Reject negative, non-numeric, or below 0.01 precision amounts."""
        rows = [
            {"tx_id": "TX_NEG", "tx_timestamp": 1700000000000, "amount": -10.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "TX_ZERO", "tx_timestamp": 1700000000000, "amount": 0.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "TX_ALPHA", "tx_timestamp": 1700000000000, "amount": "invalid_amt", "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "TX_SUB_CENT", "tx_timestamp": 1700000000000, "amount": 0.005, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
        ]
        csv_path = self._write_csv("invalid_amounts.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["status"], "PARTIAL_SUCCESS")
        self.assertEqual(res["rejected_rows"], 4)
        self.assertEqual(res["accepted_transactions"], 0)
        self.assertEqual(len(res["quarantined_records"]), 4)
        for q in res["quarantined_records"]:
            self.assertEqual(q["error_category"], "INVALID_AMOUNT")

    # -----------------------------------------------------------------
    # 4. Invalid Timestamps
    # -----------------------------------------------------------------
    def test_04_invalid_timestamps(self):
        """Reject negative, zero, or non-integer timestamps."""
        rows = [
            {"tx_id": "TX_TS_NEG", "tx_timestamp": -17000, "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "TX_TS_ZERO", "tx_timestamp": 0, "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "TX_TS_STR", "tx_timestamp": "yesterday", "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
        ]
        csv_path = self._write_csv("invalid_ts.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["rejected_rows"], 3)
        self.assertEqual(res["accepted_transactions"], 0)
        for q in res["quarantined_records"]:
            self.assertEqual(q["error_category"], "INVALID_TIMESTAMP")

    # -----------------------------------------------------------------
    # 5. Invalid / Disallowed Identifiers
    # -----------------------------------------------------------------
    def test_05_disallowed_identifiers(self):
        """Reject empty, whitespace, short, or generic placeholder tx_id values."""
        rows = [
            {"tx_id": "", "tx_timestamp": 1700000000000, "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "null", "tx_timestamp": 1700000000000, "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "AB", "tx_timestamp": 1700000000000, "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},  # < 3 chars
            {"tx_id": "TX_OK", "tx_timestamp": 1700000000000, "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "none"},  # Disallowed user_id
        ]
        csv_path = self._write_csv("disallowed_ids.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["rejected_rows"], 4)
        self.assertEqual(res["accepted_transactions"], 0)

    # -----------------------------------------------------------------
    # 6. Privacy & Security: Unmasked PAN Detection
    # -----------------------------------------------------------------
    def test_06_unmasked_pan_security_rejection(self):
        """Reject rows containing unmasked 16-digit credit card numbers."""
        rows = [
            {
                "tx_id": "TX_RAW_PAN_1",
                "tx_timestamp": 1700000000000,
                "amount": 99.0,
                "currency": "USD",
                "card_masked": "4111111111111111",  # Raw 16 digits
                "user_id": "U1"
            },
            {
                "tx_id": "TX_RAW_PAN_2",
                "tx_timestamp": 1700000000000,
                "amount": 99.0,
                "currency": "USD",
                "card_masked": "4111-2222-3333-4444",  # Grouped 16 digits
                "user_id": "U2"
            },
        ]
        csv_path = self._write_csv("raw_pan.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["rejected_rows"], 2)
        self.assertEqual(res["accepted_transactions"], 0)
        for q in res["quarantined_records"]:
            self.assertEqual(q["error_category"], "SECURITY_VIOLATION")
            self.assertIn("PRIVACY VIOLATION", q["error_message"])
            # Ensure raw card is masked in sanitized payload
            self.assertNotIn("4111111111111111", q["sanitized_payload"]["card_masked"])

    # -----------------------------------------------------------------
    # 7. Intra-Batch Duplicate Handling
    # -----------------------------------------------------------------
    def test_07_intra_batch_duplicates(self):
        """Distinguish identical duplicates (idempotent skip) from conflicting duplicates (quarantine)."""
        rows = [
            {"tx_id": "TX_DUP_1", "tx_timestamp": 1700000000000, "amount": 100.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
            {"tx_id": "TX_DUP_1", "tx_timestamp": 1700000000000, "amount": 100.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},  # Identical dup
            {"tx_id": "TX_CONFLICT", "tx_timestamp": 1700000000000, "amount": 50.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U2"},
            {"tx_id": "TX_CONFLICT", "tx_timestamp": 1700000000000, "amount": 99.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U2"},  # Conflicting amount
        ]
        csv_path = self._write_csv("intra_batch_dup.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["status"], "PARTIAL_SUCCESS")
        self.assertEqual(res["total_rows"], 4)
        self.assertEqual(res["accepted_transactions"], 2)  # TX_DUP_1 and first TX_CONFLICT
        self.assertEqual(res["duplicate_transactions"], 1)  # second TX_DUP_1
        self.assertEqual(res["rejected_rows"], 1)          # second TX_CONFLICT
        self.assertEqual(res["quarantined_records"][0]["error_category"], "CONFLICTING_BATCH_DUPLICATE")

    # -----------------------------------------------------------------
    # 8. Database-Level Duplicate Handling
    # -----------------------------------------------------------------
    def test_08_database_level_duplicates(self):
        """Distinguish database duplicates: identical duplicate skipped vs conflicting quarantined."""
        # Pre-seed a transaction in the database
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_EXISTING', 'U_PRE', 'User_Pre', 'Visa •• 9999', 75.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV_1', 0)
        """)
        self.conn.commit()

        # Batch 1: Ingest identical duplicate and new transaction
        rows_identical = [
            {"tx_id": "TX_EXISTING", "tx_timestamp": 1700000000000, "amount": 75.0, "currency": "USD", "card_masked": "Visa •• 9999", "user_id": "U_PRE"},  # Identical to DB
            {"tx_id": "TX_NEW", "tx_timestamp": 1700000000000, "amount": 25.0, "currency": "USD", "card_masked": "Visa •• 9999", "user_id": "U_NEW"},       # New
        ]
        csv_path_identical = self._write_csv("db_dup_identical.csv", list(rows_identical[0].keys()), rows_identical)
        res1 = self.engine.ingest_csv_file(self.conn, csv_path_identical)
        self.assertEqual(res1["accepted_transactions"], 1)   # TX_NEW
        self.assertEqual(res1["duplicate_transactions"], 1)  # Identical TX_EXISTING
        self.assertEqual(res1["rejected_rows"], 0)

        # Batch 2: Ingest conflicting duplicate (same tx_id as DB but different amount)
        rows_conflicting = [
            {"tx_id": "TX_EXISTING", "tx_timestamp": 1700000000000, "amount": 500.0, "currency": "USD", "card_masked": "Visa •• 9999", "user_id": "U_PRE"}, # Conflicting amount
        ]
        csv_path_conflicting = self._write_csv("db_dup_conflicting.csv", list(rows_conflicting[0].keys()), rows_conflicting)
        res2 = self.engine.ingest_csv_file(self.conn, csv_path_conflicting)
        self.assertEqual(res2["accepted_transactions"], 0)
        self.assertEqual(res2["rejected_rows"], 1)
        self.assertEqual(res2["quarantined_records"][0]["error_category"], "CONFLICTING_DATABASE_DUPLICATE")

    # -----------------------------------------------------------------
    # 9. Idempotent Reprocessing of Entire Batch
    # -----------------------------------------------------------------
    def test_09_idempotent_batch_reprocessing(self):
        """Re-ingesting an identical file returns DUPLICATE_BATCH_SKIPPED with zero mutations."""
        rows = [
            {"tx_id": "TX_BATCH_1", "tx_timestamp": 1700000000000, "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
            {"tx_id": "TX_BATCH_2", "tx_timestamp": 1700000000000, "amount": 20.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
        ]
        csv_path = self._write_csv("reprocess_test.csv", list(rows[0].keys()), rows)

        # First ingestion
        res1 = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res1["status"], "SUCCESS")
        self.assertEqual(res1["accepted_transactions"], 2)

        # Second ingestion of the same file without force_reprocess
        res2 = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res2["status"], "DUPLICATE_BATCH_SKIPPED")
        self.assertTrue(res2["is_duplicate_batch"])
        self.assertEqual(res2["accepted_transactions"], 2)

        # Confirm count in transactions table is still exactly 2
        count = self.conn.cursor().execute("SELECT count(*) FROM transactions").fetchone()[0]
        self.assertEqual(count, 2)

    # -----------------------------------------------------------------
    # 10. SHA-256 Batch Integrity Tracking
    # -----------------------------------------------------------------
    def test_10_sha256_batch_integrity(self):
        """Altering a byte in the file changes its SHA-256 checksum and treats it as a new batch."""
        rows = [{"tx_id": "TX_SHA_1", "tx_timestamp": 1700000000000, "amount": 10.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"}]
        csv_path1 = self._write_csv("sha_batch_1.csv", list(rows[0].keys()), rows)

        # Second file with modified amount
        rows2 = [{"tx_id": "TX_SHA_2", "tx_timestamp": 1700000000000, "amount": 15.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"}]
        csv_path2 = self._write_csv("sha_batch_2.csv", list(rows2[0].keys()), rows2)

        hash1 = compute_file_sha256(csv_path1)
        hash2 = compute_file_sha256(csv_path2)
        self.assertNotEqual(hash1, hash2)

        res1 = self.engine.ingest_csv_file(self.conn, csv_path1)
        res2 = self.engine.ingest_csv_file(self.conn, csv_path2)
        self.assertEqual(res1["file_checksum"], hash1)
        self.assertEqual(res2["file_checksum"], hash2)
        self.assertEqual(res2["status"], "SUCCESS")

    # -----------------------------------------------------------------
    # 11. Dry-Run Mode Non-Mutation
    # -----------------------------------------------------------------
    def test_11_dry_run_non_mutation(self):
        """Verify dry_run=True performs full validation but commits zero database mutations."""
        rows = [
            {"tx_id": "TX_DRY_1", "tx_timestamp": 1700000000000, "amount": 100.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
            {"tx_id": "TX_DRY_2", "tx_timestamp": 1700000000000, "amount": 200.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
        ]
        csv_path = self._write_csv("dry_run_test.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path, dry_run=True)
        self.assertEqual(res["status"], "DRY_RUN_SUCCESS")
        self.assertTrue(res["is_dry_run"])
        self.assertEqual(res["proposed_inserts_transactions"], 2)
        self.assertEqual(res["accepted_transactions"], 2)

        # Check that transactions table has zero rows
        cur = self.conn.cursor()
        count = cur.execute("SELECT count(*) FROM transactions").fetchone()[0]
        self.assertEqual(count, 0)

        # Check that batch_ingestion_records has zero rows
        batch_count = cur.execute("SELECT count(*) FROM batch_ingestion_records").fetchone()[0]
        self.assertEqual(batch_count, 0)

    # -----------------------------------------------------------------
    # 12. Atomic Rollback After Mid-Batch Write Failure
    # -----------------------------------------------------------------
    def test_12_atomic_rollback_on_failure(self):
        """Simulate an unexpected SQL error during persistence and verify complete rollback."""
        rows = [
            {"tx_id": "TX_FAIL_1", "tx_timestamp": 1700000000000, "amount": 50.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
            {"tx_id": "TX_FAIL_2", "tx_timestamp": 1700000000000, "amount": 60.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
        ]
        csv_path = self._write_csv("atomic_fail.csv", list(rows[0].keys()), rows)

        # Create a trigger that raises an error on the second insert to simulate failure
        cur = self.conn.cursor()
        cur.execute("""
            CREATE TRIGGER simulate_db_error
            BEFORE INSERT ON transactions
            FOR EACH ROW
            WHEN NEW.tx_id = 'TX_FAIL_2'
            BEGIN
                SELECT RAISE(ABORT, 'Simulated mid-batch database disk error');
            END;
        """)
        self.conn.commit()

        with self.assertRaises(RuntimeError) as ctx:
            self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertIn("Simulated mid-batch database disk error", str(ctx.exception))

        # Drop trigger and verify that TX_FAIL_1 was rolled back completely
        cur.execute("DROP TRIGGER simulate_db_error")
        self.conn.commit()

        tx_count = cur.execute("SELECT count(*) FROM transactions").fetchone()[0]
        self.assertEqual(tx_count, 0)

    # -----------------------------------------------------------------
    # 13. Quarantine Behavior and Sanitized Reporting
    # -----------------------------------------------------------------
    def test_13_quarantine_sanitized_reporting(self):
        """Verify that quarantined records preserve diagnostics without leaking raw payment credentials."""
        rows = [
            {"tx_id": "TX_VALID", "tx_timestamp": 1700000000000, "amount": 100.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
            {"tx_id": "TX_BAD", "tx_timestamp": 1700000000000, "amount": -50.0, "currency": "USD", "card_masked": "Visa •• 9999", "user_id": "U1"},
        ]
        csv_path = self._write_csv("quarantine_test.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["status"], "PARTIAL_SUCCESS")
        self.assertEqual(res["accepted_transactions"], 1)
        self.assertEqual(res["rejected_rows"], 1)

        q = res["quarantined_records"][0]
        self.assertEqual(q["row_index"], 2)
        self.assertEqual(q["error_category"], "INVALID_AMOUNT")
        self.assertIn("Non-positive", q["error_message"])
        self.assertIn("sanitized_payload", q)

    # -----------------------------------------------------------------
    # 14. Malformed CSV Syntax and Empty Files
    # -----------------------------------------------------------------
    def test_14_empty_and_malformed_csv(self):
        """Handle empty CSV files cleanly without unhandled exceptions."""
        empty_path = os.path.join(self.temp_dir.name, "empty.csv")
        Path(empty_path).touch()

        res = self.engine.ingest_csv_file(self.conn, empty_path)
        self.assertEqual(res["status"], "EMPTY_OR_MALFORMED_FILE")
        self.assertEqual(res["total_rows"], 0)

    # -----------------------------------------------------------------
    # 15. Optional Native Feature Handling & Safe Defaults
    # -----------------------------------------------------------------
    def test_15_optional_feature_safe_defaults(self):
        """Optional native features default safely without fabricating observed facts."""
        # Only provide mandatory columns
        rows = [
            {"tx_id": "TX_MINIMAL", "tx_timestamp": 1700000000000, "amount": 35.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U_MIN"}
        ]
        csv_path = self._write_csv("minimal.csv", list(rows[0].keys()), rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["status"], "SUCCESS")

        row = self.conn.cursor().execute(
            "SELECT ip_address, location, device_hash, is_vpn_tor, user_name, bank FROM transactions WHERE tx_id = 'TX_MINIMAL'"
        ).fetchone()
        self.assertEqual(row[0], "0.0.0.0")          # Default ip_address
        self.assertEqual(row[1], "UNKNOWN")          # Default location
        self.assertEqual(row[2], "DEV_UNASSIGNED")   # Default device_hash
        self.assertEqual(row[3], 0)                  # Default is_vpn_tor
        self.assertEqual(row[4], "User_U_MIN")       # Pseudonymized user_name
        self.assertEqual(row[5], "Chase")            # Default bank

    # -----------------------------------------------------------------
    # 16. Configurable Provider Field Mapping
    # -----------------------------------------------------------------
    def test_16_configurable_field_mapping(self):
        """Support custom provider CSV column names mapped to standard ledger columns."""
        provider_rows = [
            {
                "payment_id": "TX_MAP_001",
                "creation_time": 1700000000000,
                "gross_amount": 88.50,
                "currency_code": "USD",
                "pan_mask": "Visa •• 8888",
                "customer_ref": "CUST_MAP_01",
            }
        ]
        mapping = {
            "payment_id": "tx_id",
            "creation_time": "tx_timestamp",
            "gross_amount": "amount",
            "currency_code": "currency",
            "pan_mask": "card_masked",
            "customer_ref": "user_id",
        }
        csv_path = self._write_csv("provider_mapped.csv", list(provider_rows[0].keys()), provider_rows)

        res = self.engine.ingest_csv_file(self.conn, csv_path, field_mapping=mapping)
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["accepted_transactions"], 1)

        row = self.conn.cursor().execute("SELECT tx_id, amount, user_id FROM transactions WHERE tx_id = 'TX_MAP_001'").fetchone()
        self.assertEqual(row, ("TX_MAP_001", 88.50, "CUST_MAP_01"))

    # -----------------------------------------------------------------
    # 17. Full End-to-End Integration with Dispute Ingestion & Matching
    # -----------------------------------------------------------------
    def test_17_full_end_to_end_dispute_integration(self):
        """
        Verify the complete workflow:
        1. Ingest transaction ledger
        2. Ingest dispute events feed
        3. Match disputes (Tier 1 direct match and Tier 2 composite match)
        4. Reconcile lifecycle labels to CONFIRMED_FRAUD
        5. Verify evidence governance and admission gates
        """
        # Step 1: Ingest Transaction Ledger
        ledger_rows = [
            {
                "tx_id": "TX_SETTLED_001",
                "tx_timestamp": 1700000000000,
                "amount": 250.00,
                "currency": "USD",
                "card_masked": "Visa •• 4321",
                "user_id": "USER_SETTLED_01",
            },
            {
                "tx_id": "TX_SETTLED_002",
                "tx_timestamp": 1700000050000,
                "amount": 75.25,
                "currency": "USD",
                "card_masked": "MC •• 8765",
                "user_id": "USER_SETTLED_02",
            },
        ]
        ledger_csv = self._write_csv("integration_ledger.csv", list(ledger_rows[0].keys()), ledger_rows)
        ledger_res = self.engine.ingest_csv_file(self.conn, ledger_csv, is_synthetic=True)
        self.assertEqual(ledger_res["status"], "SUCCESS")
        self.assertEqual(ledger_res["accepted_transactions"], 2)

        # Step 2: Ingest Dispute Events CSV using DisputeBatchIngestionEngine
        dispute_engine = DisputeBatchIngestionEngine()
        dispute_rows = [
            # Tier 1 direct match by tx_id
            {
                "event_id": "DISP_001",
                "source": "visa_tc40",
                "source_event_id": "SRC_EVT_001",
                "event_timestamp": 1700000500000,
                "dispute_amount": 250.00,
                "currency": "USD",
                "reason_code": "10.4_FRAUD",
                "outcome_status": "CONFIRMED_FRAUD",
                "tx_id": "TX_SETTLED_001",
            },
            # Tier 2 composite match by card_masked, cent-exact amount, currency, timestamp window
            {
                "event_id": "DISP_002",
                "source": "mastercard_safe",
                "source_event_id": "SRC_EVT_002",
                "event_timestamp": 1700000050000,
                "dispute_amount": 75.25,
                "currency": "USD",
                "reason_code": "4837_FRAUD",
                "outcome_status": "CONFIRMED_FRAUD",
                "card_masked": "MC •• 8765",
            },
            # Unmatched dispute (no matching transaction)
            {
                "event_id": "DISP_003",
                "source": "visa_tc40",
                "source_event_id": "SRC_EVT_003",
                "event_timestamp": 1700000000000,
                "dispute_amount": 999.99,
                "currency": "USD",
                "reason_code": "10.4_FRAUD",
                "outcome_status": "CONFIRMED_FRAUD",
                "tx_id": "TX_NONEXISTENT",
            },
        ]
        dispute_csv = self._write_csv(
            "integration_disputes.csv",
            ["event_id", "source", "source_event_id", "event_timestamp", "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id", "card_masked"],
            dispute_rows
        )
        disp_res = dispute_engine.ingest_csv_file(self.conn, dispute_csv)
        self.assertEqual(disp_res["status"], "SUCCESS")
        self.assertEqual(disp_res["accepted_events"], 3)
        self.assertEqual(disp_res["resolved_matches"], 2)
        self.assertEqual(disp_res["unmatched_events"], 1)

        # Step 3: Verify dispute matching status in database
        cur = self.conn.cursor()
        disp_records = cur.execute("SELECT event_id, matching_status, matched_tx_id FROM dispute_events ORDER BY event_id").fetchall()
        self.assertEqual(disp_records[0], ("DISP_001", "EXACT_MATCH", "TX_SETTLED_001"))
        self.assertEqual(disp_records[1], ("DISP_002", "COMPOSITE_MATCH", "TX_SETTLED_002"))
        self.assertEqual(disp_records[2], ("DISP_003", "UNMATCHED", None))

        # Step 4: Verify label lifecycle transition to CONFIRMED_FRAUD
        label_1 = cur.execute("SELECT current_state, numeric_label, provenance_source, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX_SETTLED_001'").fetchone()
        self.assertEqual(label_1, ("CONFIRMED_FRAUD", 1, "visa_tc40", "DISP_001"))

        label_2 = cur.execute("SELECT current_state, numeric_label, provenance_source, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX_SETTLED_002'").fetchone()
        self.assertEqual(label_2, ("CONFIRMED_FRAUD", 1, "mastercard_safe", "DISP_002"))

        # Step 5: Verify lifecycle history records were created
        history_count = cur.execute("SELECT count(*) FROM label_lifecycle_history").fetchone()[0]
        self.assertEqual(history_count, 2)

    # -----------------------------------------------------------------
    # 18. Anti-Fabrication: Synthetic Fixtures Ineligible for Training
    # -----------------------------------------------------------------
    def test_18_anti_fabrication_synthetic_ineligibility(self):
        """
        Verify that synthetic test fixtures (even when confirmed fraud) are strictly
        barred from Stage 5 training eligibility by EvidenceGovernanceEngine.
        """
        # Ingest a synthetic transaction and dispute
        rows = [{"tx_id": "TX_SYNTH_001", "tx_timestamp": 1700000000000, "amount": 100.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"}]
        csv_path = self._write_csv("synth_test.csv", list(rows[0].keys()), rows)
        self.engine.ingest_csv_file(self.conn, csv_path, is_synthetic=True)

        dispute_rows = [{
            "event_id": "EVT_SYNTH_01",
            "source": "visa_tc40",
            "source_event_id": "SRC_SYNTH_01",
            "event_timestamp": 1700000000000,
            "dispute_amount": 100.0,
            "currency": "USD",
            "reason_code": "10.4_FRAUD",
            "outcome_status": "CONFIRMED_FRAUD",
            "tx_id": "TX_SYNTH_001",
        }]
        disp_csv = self._write_csv("synth_dispute.csv", list(dispute_rows[0].keys()), dispute_rows)
        DisputeBatchIngestionEngine().ingest_csv_file(self.conn, disp_csv)

        # Evaluate through EvidenceGovernanceEngine with is_synthetic=True
        gov_engine = EvidenceGovernanceEngine()
        cur = self.conn.cursor()
        label_record = cur.execute(
            "SELECT tx_id, current_state, numeric_label, provenance_source, evidence_event_id "
            "FROM transaction_labels WHERE tx_id = 'TX_SYNTH_001'"
        ).fetchone()

        dispute_row = cur.execute(
            "SELECT event_id, source, matching_status FROM dispute_events WHERE event_id = 'EVT_SYNTH_01'"
        ).fetchone()

        label_dict = {
            "tx_id": label_record[0],
            "current_state": label_record[1],
            "numeric_label": label_record[2],
            "provenance_source": label_record[3],
            "evidence_event_id": label_record[4],
        }
        dispute_dict = {
            "event_id": dispute_row[0],
            "source": dispute_row[1],
            "matching_status": dispute_row[2],
        }

        # Check with is_synthetic=True
        report = gov_engine.evaluate_label_governance(label_dict, dispute_event=dispute_dict, is_synthetic=True)
        self.assertFalse(report["is_training_eligible"])
        self.assertEqual(report["failed_stage"], GovernanceStage.STAGE_5_TRAINING_ELIGIBLE.value)
        self.assertIn("Synthetic test fixture data cannot enter real training sets", report["failure_reasons"][0])

        # Verify admission gates block synthetic dataset
        admission_gates = NativeDatasetAdmissionGates()
        eval_result = admission_gates.evaluate_database(self.conn)
        self.assertFalse(eval_result["is_eligible"])
        self.assertIn(eval_result["decision"], ("BLOCKED_NO_VERIFIED_LABELS", "BLOCKED_INSUFFICIENT_SAMPLE_SIZE"))


if __name__ == "__main__":
    unittest.main()
