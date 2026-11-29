"""
SENTINEL AI ML — Phase 9 Ingestion Pipeline & Quality Assurance Test Suite
Tests all 17 architectural and data-plumbing requirements:
1. Matching Tier 1: exact direct tx_id match
2. Matching Tier 1: exact ARN match
3. Matching Tier 1: exact Network TX ID match
4. Matching Tier 1: exact RRN match
5. Matching Tier 2: composite match (card, cent-exact amount, currency, timestamp +/- 300s)
6. Matching Tier 3: ambiguous match quarantine (multiple candidates in window)
7. Matching Tier 4: unmatched orphan handling (no candidate found)
8. Duplicate batch ingestion detection via SHA-256 checksum (idempotency)
9. Row-level schema validation and error quarantine
10. Intra-batch duplicate event deduplication
11. Lifecycle maturation state transitions (UNMATURED -> MATURING -> CONFIRMED_LEGITIMATE)
12. Dispute reconciliation: transition to CONFIRMED_FRAUD with immutable history
13. Dispute reversal: transition to DISPUTE_REVERSED with audit trail
14. Stratified Bernoulli audit sampling (1% baseline, 3% for >= $500, 100% alerts)
15. Inverse probability weight (IPW) calculation
16. Point-in-time native 9-feature Parquet export, split partitions, and manifest
17. Database migration engine: backup verification, schema V1 DDL, data preservation, and rollback
"""

import os
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from src.ingestion.migration import (
    verify_database_integrity,
    backup_database,
    restore_database,
    get_schema_version,
    apply_migrations,
    SCHEMA_V1_DDL,
)
from src.ingestion.matching import (
    DeterministicTransactionMatcher,
)
from src.ingestion.label_lifecycle import (
    LabelLifecycleEngine,
    DEFAULT_HORIZONS,
)
from src.ingestion.audit_sampling import (
    AuditSamplingController,
)
from src.ingestion.csv_ingestion import (
    DisputeBatchIngestionEngine,
    compute_file_sha256,
)
from src.ingestion.dataset_exporter import (
    VersionedDatasetExporter,
    EXPORT_COLUMNS,
    pseudonymize_identifier,
)


def init_mock_java_database(db_path: str) -> None:
    """Creates a mock of the Java application's pre-migration SQLite schema."""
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

    # Seed mock user profile
    cur.execute("""
        INSERT INTO user_profiles (
            user_id, full_name, primary_location, trusted_device,
            avg_amount, std_dev, tx_count, chargeback_count, is_blacklisted,
            last_seen_timestamp, last_seen_location
        ) VALUES (
            'U1001', 'Alice User', 'New York, USA', 'DEV_HASH_TRUSTED_1',
            100.0, 25.0, 10, 0, 0, 1700000000000, 'New York, USA'
        )
    """)

    conn.commit()
    conn.close()


class TestCSVIngestionAndPipeline(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "test_sentinel.db")
        init_mock_java_database(self.db_path)

        # Apply schema V1 migration to the test database
        apply_migrations(self.db_path, target_version=1)
        self.conn = sqlite3.connect(self.db_path)

        # Insert reference transactions for matching and lifecycle tests
        cur = self.conn.cursor()
        cur.executemany("""
            INSERT INTO transactions (
                tx_id, user_id, user_name, card_masked, amount, currency,
                tx_timestamp, ip_address, location, device_hash, is_vpn_tor,
                bank, risk_score, verdict, dominant_threat, analyst_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            # Direct match target
            ("TX_TEST_001", "U1001", "Alice User", "****1111", 125.50, "USD", 1700005000000, "192.168.1.1", "New York, USA", "DEV_HASH_TRUSTED_1", 0, "Chase", 12, "APPROVED", "NONE", "PENDING"),
            # ARN / Key match target
            ("ARN_9988776655", "U1001", "Alice User", "****2222", 250.00, "USD", 1700005800000, "192.168.1.1", "New York, USA", "DEV_HASH_TRUSTED_1", 0, "Chase", 15, "APPROVED", "NONE", "PENDING"),
            # Network TX ID match target
            ("NET_TX_987654", "U1001", "Alice User", "****3333", 310.00, "USD", 1700006000000, "192.168.1.1", "New York, USA", "DEV_HASH_TRUSTED_1", 0, "Chase", 10, "APPROVED", "NONE", "PENDING"),
            # RRN match target
            ("RRN_11223344", "U1001", "Alice User", "****4444", 420.00, "USD", 1700006200000, "192.168.1.1", "New York, USA", "DEV_HASH_TRUSTED_1", 0, "Chase", 10, "APPROVED", "NONE", "PENDING"),
            # Composite match target (single candidate)
            ("TX_COMPOSITE_01", "U1001", "Alice User", "****1234", 45.00, "USD", 1700006950000, "192.168.1.1", "New York, USA", "DEV_HASH_TRUSTED_1", 0, "Chase", 20, "APPROVED", "NONE", "PENDING"),
            # Reversal target
            ("TX_TEST_004", "U1001", "Alice User", "****5555", 89.99, "USD", 1700008000000, "192.168.1.1", "New York, USA", "DEV_HASH_TRUSTED_1", 0, "Chase", 18, "APPROVED", "NONE", "PENDING"),
            # Ambiguous match targets (two transactions with identical card, amount, currency within 60s)
            ("TX_AMBIG_A", "U1001", "Alice User", "****9999", 100.00, "USD", 1700005000000, "192.168.1.1", "New York, USA", "DEV_HASH_TRUSTED_1", 0, "Chase", 10, "APPROVED", "NONE", "PENDING"),
            ("TX_AMBIG_B", "U1001", "Alice User", "****9999", 100.00, "USD", 1700005020000, "192.168.1.1", "New York, USA", "DEV_HASH_TRUSTED_1", 0, "Chase", 10, "APPROVED", "NONE", "PENDING"),
        ])
        self.conn.commit()

        # Seed initial label entries for transactions
        cur.execute("""
            INSERT OR IGNORE INTO transaction_labels (
                tx_id, current_state, numeric_label, provenance_source,
                evidence_event_id, last_updated_timestamp, is_audit_sample,
                inclusion_probability, inverse_probability_weight
            )
            SELECT tx_id, 'UNMATURED', NULL, 'LEGACY_APP_TELEMETRY', NULL, tx_timestamp, 0, 0.0, 1.0
            FROM transactions
        """)
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    # 1. Matching Tier 1: Direct tx_id match
    def test_tier1_exact_direct_tx_id_match(self):
        matcher = DeterministicTransactionMatcher()
        dispute_record = {
            "tx_id": "TX_TEST_001",
            "amount": 125.50,
            "currency": "USD",
            "event_timestamp": 1700005000000,
        }
        res = matcher.match_event(self.conn, dispute_record)
        self.assertEqual(res["matching_status"], "EXACT_MATCH")
        self.assertEqual(res["matched_tx_id"], "TX_TEST_001")
        self.assertIsNone(res["candidate_tx_ids"])

    # 2. Matching Tier 1: ARN match
    def test_tier1_exact_arn_match(self):
        matcher = DeterministicTransactionMatcher()
        dispute_record = {
            "acquirer_reference_number": "ARN_9988776655",
            "amount": 250.00,
            "currency": "USD",
            "event_timestamp": 1700005800000,
        }
        res = matcher.match_event(self.conn, dispute_record)
        self.assertEqual(res["matching_status"], "EXACT_MATCH")
        self.assertEqual(res["matched_tx_id"], "ARN_9988776655")

    # 3. Matching Tier 1: Network TX ID match
    def test_tier1_exact_network_tx_id_match(self):
        matcher = DeterministicTransactionMatcher()
        dispute_record = {
            "network_transaction_id": "NET_TX_987654",
            "amount": 310.00,
            "currency": "USD",
            "event_timestamp": 1700006000000,
        }
        res = matcher.match_event(self.conn, dispute_record)
        self.assertEqual(res["matching_status"], "EXACT_MATCH")
        self.assertEqual(res["matched_tx_id"], "NET_TX_987654")

    # 4. Matching Tier 1: RRN match
    def test_tier1_exact_rrn_match(self):
        matcher = DeterministicTransactionMatcher()
        dispute_record = {
            "retrieval_reference_number": "RRN_11223344",
            "amount": 420.00,
            "currency": "USD",
            "event_timestamp": 1700006200000,
        }
        res = matcher.match_event(self.conn, dispute_record)
        self.assertEqual(res["matching_status"], "EXACT_MATCH")
        self.assertEqual(res["matched_tx_id"], "RRN_11223344")

    # 5. Matching Tier 2: Composite fallback match
    def test_tier2_composite_match_exact_one(self):
        matcher = DeterministicTransactionMatcher(timestamp_tolerance_ms=300_000)
        dispute_record = {
            "card_masked": "****1234",
            "dispute_amount": 45.00,
            "currency": "USD",
            "event_timestamp": 1700007000000,  # 50s after tx timestamp 1700006950000
        }
        res = matcher.match_event(self.conn, dispute_record)
        self.assertEqual(res["matching_status"], "COMPOSITE_MATCH")
        self.assertEqual(res["matched_tx_id"], "TX_COMPOSITE_01")
        self.assertIsNone(res["candidate_tx_ids"])

    # 6. Matching Tier 3: Ambiguous match quarantine
    def test_tier3_ambiguous_match_quarantine(self):
        matcher = DeterministicTransactionMatcher(timestamp_tolerance_ms=300_000)
        dispute_record = {
            "card_masked": "****9999",
            "dispute_amount": 100.00,
            "currency": "USD",
            "event_timestamp": 1700005010000,  # Exactly between TX_AMBIG_A and TX_AMBIG_B
        }
        res = matcher.match_event(self.conn, dispute_record)
        self.assertEqual(res["matching_status"], "AMBIGUOUS_MATCH")
        self.assertIsNone(res["matched_tx_id"])
        self.assertEqual(set(res["candidate_tx_ids"]), {"TX_AMBIG_A", "TX_AMBIG_B"})

    # 7. Matching Tier 4: Unmatched orphan handling
    def test_tier4_unmatched_orphan_handling(self):
        matcher = DeterministicTransactionMatcher()
        dispute_record = {
            "card_masked": "****0000",
            "dispute_amount": 99999.99,
            "currency": "EUR",
            "event_timestamp": 1700005000000,
        }
        res = matcher.match_event(self.conn, dispute_record)
        self.assertEqual(res["matching_status"], "UNMATCHED")
        self.assertIsNone(res["matched_tx_id"])
        self.assertIsNone(res["candidate_tx_ids"])

    # 8. Duplicate batch ingestion detection via SHA-256 (idempotency)
    def test_duplicate_batch_detection_idempotency(self):
        engine = DisputeBatchIngestionEngine()
        fixture_csv = "tests/fixtures/valid_dispute_feed.csv"

        # First ingestion
        res1 = engine.ingest_csv_file(self.conn, fixture_csv)
        self.assertEqual(res1["status"], "SUCCESS")
        self.assertEqual(res1["accepted_events"], 4)

        # Duplicate ingestion of identical file
        res2 = engine.ingest_csv_file(self.conn, fixture_csv)
        self.assertEqual(res2["status"], "DUPLICATE_BATCH_SKIPPED")
        self.assertIn("identical SHA-256 checksum", res2["message"])

    # 9. Row-level schema validation rejections
    def test_row_level_validation_rejections(self):
        engine = DisputeBatchIngestionEngine()
        fixture_csv = "tests/fixtures/malformed_dispute_feed.csv"

        res = engine.ingest_csv_file(self.conn, fixture_csv)
        # 1 valid row (EVT_VALID_05), 4 rejected rows (negative amount, bad currency, unknown status, bad timestamp)
        self.assertEqual(res["rejected_rows"], 4)
        self.assertEqual(res["accepted_events"], 1)
        self.assertEqual(len(res["row_errors"]), 4)

        # Check that error descriptions are clear and informative
        err_reasons = " ".join([err["error"] for err in res["row_errors"]])
        self.assertIn("dispute_amount", err_reasons)
        self.assertIn("currency", err_reasons)
        self.assertIn("outcome_status", err_reasons)
        self.assertIn("event_timestamp", err_reasons)

    # 10. Intra-batch duplicate event deduplication
    def test_intrabatch_duplicate_deduplication(self):
        engine = DisputeBatchIngestionEngine()
        temp_csv = Path(self.temp_dir.name) / "intra_dup.csv"
        # CSV with two identical (source, source_event_id) rows
        with open(temp_csv, "w", encoding="utf-8") as f:
            f.write("event_id,source,source_event_id,event_timestamp,dispute_amount,currency,reason_code,outcome_status,tx_id\n")
            f.write("EVT_D1,VISA_TC40,V_DUP_01,1700005000000,50.00,USD,10.4_FRAUD,CONFIRMED_FRAUD,TX_TEST_001\n")
            f.write("EVT_D2,VISA_TC40,V_DUP_01,1700005000000,50.00,USD,10.4_FRAUD,CONFIRMED_FRAUD,TX_TEST_001\n")

        res = engine.ingest_csv_file(self.conn, str(temp_csv))
        self.assertEqual(res["total_rows"], 2)
        self.assertEqual(res["accepted_events"], 1)
        self.assertEqual(res["duplicate_events"], 1)

    # 11. Lifecycle maturation state transitions
    def test_lifecycle_maturation_transitions(self):
        lifecycle = LabelLifecycleEngine()
        cur = self.conn.cursor()

        # Insert a clean transaction with timestamp T0
        t0 = 1700000000000
        cur.execute("""
            INSERT INTO transactions (
                tx_id, user_id, user_name, card_masked, amount, currency,
                tx_timestamp, ip_address, location, device_hash, is_vpn_tor
            ) VALUES ('TX_MATURE_TEST', 'U1001', 'Alice User', '****1234', 60.0, 'USD', ?, '1.1.1.1', 'NY', 'DEV1', 0)
        """, (t0,))
        cur.execute("""
            INSERT INTO transaction_labels (
                tx_id, current_state, numeric_label, provenance_source,
                last_updated_timestamp
            ) VALUES ('TX_MATURE_TEST', 'UNMATURED', NULL, 'LEGACY_APP_TELEMETRY', ?)
        """, (t0,))
        self.conn.commit()

        # Step A: 35 days later -> should progress to MATURING
        t_35d = t0 + (35 * 24 * 3600 * 1000)
        res_35 = lifecycle.evaluate_maturation(self.conn, as_of_timestamp_ms=t_35d)
        state_35 = cur.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX_MATURE_TEST'").fetchone()
        self.assertEqual(state_35[0], "MATURING")
        self.assertIsNone(state_35[1])

        # Step B: 95 days later -> should mature to CONFIRMED_LEGITIMATE (numeric_label = 0)
        t_95d = t0 + (95 * 24 * 3600 * 1000)
        res_95 = lifecycle.evaluate_maturation(self.conn, as_of_timestamp_ms=t_95d)
        state_95 = cur.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX_MATURE_TEST'").fetchone()
        self.assertEqual(state_95[0], "CONFIRMED_LEGITIMATE")
        self.assertEqual(state_95[1], 0)

    # 12. Dispute reconciliation: transition to CONFIRMED_FRAUD
    def test_dispute_reconciliation_fraud(self):
        engine = DisputeBatchIngestionEngine()
        fixture_csv = "tests/fixtures/valid_dispute_feed.csv"

        engine.ingest_csv_file(self.conn, fixture_csv)
        cur = self.conn.cursor()

        # TX_TEST_001 was matched with EVT_1001 (CONFIRMED_FRAUD)
        label_row = cur.execute("SELECT current_state, numeric_label, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX_TEST_001'").fetchone()
        self.assertEqual(label_row[0], "CONFIRMED_FRAUD")
        self.assertEqual(label_row[1], 1)
        self.assertEqual(label_row[2], "EVT_1001")

        # Verify immutable history log
        history = cur.execute("SELECT previous_state, new_state, numeric_label, actor FROM label_lifecycle_history WHERE tx_id = 'TX_TEST_001'").fetchall()
        self.assertGreaterEqual(len(history), 1)
        self.assertEqual(history[-1][1], "CONFIRMED_FRAUD")
        self.assertEqual(history[-1][2], 1)

    # 13. Dispute reversal: transition to DISPUTE_REVERSED
    def test_dispute_reversal_handling(self):
        engine = DisputeBatchIngestionEngine()
        fixture_csv = "tests/fixtures/valid_dispute_feed.csv"

        engine.ingest_csv_file(self.conn, fixture_csv)
        cur = self.conn.cursor()

        # TX_TEST_004 was matched with EVT_1004 (DISPUTE_REVERSED)
        label_row = cur.execute("SELECT current_state, numeric_label, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX_TEST_004'").fetchone()
        self.assertEqual(label_row[0], "DISPUTE_REVERSED")
        self.assertEqual(label_row[1], 0)
        self.assertEqual(label_row[2], "EVT_1004")

    # 14. Stratified Bernoulli audit sampling policy & determinism
    def test_audit_sampling_bernoulli_policy(self):
        sampler = AuditSamplingController(
            base_probability=0.010,
            high_value_threshold=500.0,
            high_value_probability=0.030,
            random_seed=42,
        )

        # Standard amount (< 500)
        stratum_std, prob_std = sampler.determine_stratum_and_prob(150.0, "APPROVED")
        self.assertEqual(stratum_std, "LOW_VALUE_APPROVED")
        self.assertAlmostEqual(prob_std, 0.010)

        # High value amount (>= 500)
        stratum_high, prob_high = sampler.determine_stratum_and_prob(750.0, "APPROVED")
        self.assertEqual(stratum_high, "HIGH_VALUE_APPROVED")
        self.assertAlmostEqual(prob_high, 0.030)

        # Alerts (100% sampling rate)
        stratum_alert, prob_alert = sampler.determine_stratum_and_prob(50.0, "CHALLENGE_3DS")
        self.assertEqual(stratum_alert, "CHALLENGED_ALERT")
        self.assertAlmostEqual(prob_alert, 1.0)

        # Deterministic sampling check: run 100 draws with seed 42, verify reproducible outcomes
        sampler.set_seed(42)
        draws_1 = [sampler.rng.random() for _ in range(100)]
        sampler.set_seed(42)
        draws_2 = [sampler.rng.random() for _ in range(100)]
        self.assertEqual(draws_1, draws_2)

    # 15. Audit sampling inverse probability weight (IPW) calculation
    def test_audit_sampling_ipw_calculation(self):
        sampler = AuditSamplingController(
            base_probability=0.010,
            high_value_threshold=500.0,
            high_value_probability=0.030,
            random_seed=123,
        )

        res_std = sampler.sample_transaction(self.conn, "TX_SMPL_STD", amount=100.0, verdict="APPROVED")
        self.assertAlmostEqual(res_std["inverse_probability_weight"], 100.0)

        res_high = sampler.sample_transaction(self.conn, "TX_SMPL_HIGH", amount=1200.0, verdict="APPROVED")
        self.assertAlmostEqual(res_high["inverse_probability_weight"], 1.0 / 0.030, places=4)

        res_alert = sampler.sample_transaction(self.conn, "TX_SMPL_ALERT", amount=50.0, verdict="AUTO_BLOCKED")
        self.assertAlmostEqual(res_alert["inverse_probability_weight"], 1.0)

        # Verify idempotency: sampling the same transaction returns existing record without re-drawing
        res_repeat = sampler.sample_transaction(self.conn, "TX_SMPL_STD", amount=100.0, verdict="APPROVED")
        self.assertFalse(res_repeat["is_newly_evaluated"])
        self.assertEqual(res_std["random_draw_value"], res_repeat["random_draw_value"])

    # 16. Point-in-time native 9-feature Parquet export, split partitions, and manifest
    def test_dataset_exporter_parquet_and_manifest(self):
        export_dir = Path(self.temp_dir.name) / "exports"
        exporter = VersionedDatasetExporter(export_dir=str(export_dir))

        # First populate verified mature labels for our test transactions
        cur = self.conn.cursor()
        cur.execute("UPDATE transaction_labels SET current_state = 'CONFIRMED_FRAUD', numeric_label = 1 WHERE tx_id IN ('TX_TEST_001', 'ARN_9988776655')")
        cur.execute("UPDATE transaction_labels SET current_state = 'CONFIRMED_LEGITIMATE', numeric_label = 0 WHERE tx_id IN ('NET_TX_987654', 'RRN_11223344', 'TX_COMPOSITE_01', 'TX_TEST_004')")
        self.conn.commit()

        res = exporter.export_dataset(self.conn, version="v1.0.0-test", train_ratio=0.50, val_ratio=0.25, test_ratio=0.25)
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["total_records"], 6)

        # Verify export directory contents
        partition_dir = export_dir / "v1.0.0-test"
        self.assertTrue((partition_dir / "train_partition.parquet").exists())
        self.assertTrue((partition_dir / "validation_partition.parquet").exists())
        self.assertTrue((partition_dir / "test_partition.parquet").exists())
        self.assertTrue((partition_dir / "dataset_manifest.json").exists())

        # Inspect train parquet schema and columns
        df_train = pd.read_parquet(partition_dir / "train_partition.parquet")
        for col in EXPORT_COLUMNS:
            self.assertIn(col, df_train.columns)

        # Verify no PII or post-outcome fields exist in export
        forbidden_cols = ["card_masked", "user_name", "risk_score", "verdict", "dominant_threat", "analyst_status", "ip_address"]
        for col in forbidden_cols:
            self.assertNotIn(col, df_train.columns)

        # Verify manifest JSON
        with open(partition_dir / "dataset_manifest.json", "r", encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual(manifest["dataset_version"], "v1.0.0-test")
        self.assertEqual(manifest["total_records"], 6)
        self.assertIn("train", manifest["partitions"])
        self.assertIn("validation", manifest["partitions"])
        self.assertIn("test", manifest["partitions"])

    # 17. Database migration engine: backup, schema V1 DDL, data preservation, and rollback
    def test_database_migration_backup_and_rollback(self):
        fresh_db = Path(self.temp_dir.name) / "migration_test.db"
        init_mock_java_database(str(fresh_db))

        # Seed pre-migration data
        conn_pre = sqlite3.connect(fresh_db)
        conn_pre.execute("""
            INSERT INTO transactions (
                tx_id, user_id, user_name, card_masked, amount, currency,
                tx_timestamp, ip_address, location, device_hash, is_vpn_tor,
                analyst_status
            ) VALUES ('PRE_MIG_01', 'U1001', 'Alice', '****1111', 50.0, 'USD', 1700000000000, '1.1.1.1', 'NY', 'DEV1', 0, 'APPROVED_OVERRIDE')
        """)
        conn_pre.commit()
        conn_pre.close()

        # Step 1: Pre-migration user_version is 0
        v_pre = get_schema_version(str(fresh_db))
        self.assertEqual(v_pre, 0)

        # Step 2: Create verified online backup
        backup_path = backup_database(str(fresh_db))
        self.assertTrue(Path(backup_path).exists())
        ok_backup, _ = verify_database_integrity(backup_path)
        self.assertTrue(ok_backup)

        # Step 3: Apply migrations to V1
        mig_res = apply_migrations(str(fresh_db), target_version=1)
        self.assertEqual(mig_res["status"], "SUCCESS")
        self.assertEqual(mig_res["current_version"], 1)

        # Step 4: Verify existing transaction is preserved and seeded in transaction_labels
        conn_mig = sqlite3.connect(fresh_db)
        row = conn_mig.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'PRE_MIG_01'").fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "CONFIRMED_LEGITIMATE")  # APPROVED_OVERRIDE seeds as CONFIRMED_LEGITIMATE
        self.assertEqual(row[1], 0)
        conn_mig.close()

        # Step 5: Test rollback / restore from backup
        restore_database(backup_path, str(fresh_db))
        v_post_restore = get_schema_version(str(fresh_db))
        self.assertEqual(v_post_restore, 0)  # Rolled back to version 0

        # Verify integrity of restored database
        ok_restored, _ = verify_database_integrity(str(fresh_db))
        self.assertTrue(ok_restored)


if __name__ == "__main__":
    unittest.main()
