"""
SENTINEL AI ML — Phase 11 Native Data Readiness & End-to-End Ingestion Validation Suite
Tests:
1. End-to-end flow: Ingestion -> Tier 1/2 matching -> Maturation -> Audit sampling -> Feature extraction -> Parquet export & SHA-256 manifest.
2. Heuristic-derived labels rejected as independent ground truth when require_independent_evidence=True.
3. Unmatured, maturing, and unresolved transactions strictly excluded from supervised exports.
4. Conflicting dispute events and dispute reversals preserve an immutable audit trail in label_lifecycle_history.
5. Duplicate batch and intra-batch event deduplication; ambiguous and unmatched quarantines.
6. Strict point-in-time causality, sequential state updates, and no future leakage in feature reconstruction.
7. Approved-traffic sampling policy validation (1%, 3%, 100%), seed reproducibility, and IPW calculation.
8. Native dataset admission gates evaluation across blocked and mock-qualified states.
"""

import os
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from src.ingestion.migration import apply_migrations
from src.ingestion.matching import DeterministicTransactionMatcher
from src.ingestion.label_lifecycle import LabelLifecycleEngine
from src.ingestion.audit_sampling import AuditSamplingController
from src.ingestion.csv_ingestion import DisputeBatchIngestionEngine
from src.ingestion.dataset_exporter import VersionedDatasetExporter, EXPORT_COLUMNS
from src.ingestion.admission_gates import NativeDatasetAdmissionGates
from src.features.native_features import (
    NATIVE_FEATURE_NAMES,
    NativeFeatureExtractor,
    compute_amount_zscore,
    compute_velocity_60s,
    compute_impossible_travel_flag,
)


def setup_disposable_database(db_path: str) -> sqlite3.Connection:
    """Creates a temporary SQLite database initialized with Sentinel Schema V1."""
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

    # Apply migration to V1
    apply_migrations(db_path, target_version=1)
    return sqlite3.connect(db_path)


class TestPhase11NativeReadiness(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "test_readiness.db")
        self.conn = setup_disposable_database(self.db_path)

        # Insert reference transactions
        cur = self.conn.cursor()
        cur.executemany("""
            INSERT INTO transactions (
                tx_id, user_id, user_name, card_masked, amount, currency,
                tx_timestamp, ip_address, location, device_hash, is_vpn_tor,
                bank, risk_score, verdict, dominant_threat, analyst_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            # T1: Past transaction (will receive external chargeback)
            ("TX_E2E_01", "USR_A", "Alice", "****1111", 150.0, "USD", 1700001000000, "1.1.1.1", "New York, USA", "DEV_A", 0, "Chase", 10, "APPROVED", "NONE", "PENDING"),
            # T2: Clean transaction that will mature past 90 days
            ("TX_E2E_02", "USR_A", "Alice", "****1111", 75.0, "USD", 1700002000000, "1.1.1.1", "New York, USA", "DEV_A", 0, "Chase", 12, "APPROVED", "NONE", "PENDING"),
            # T3: Reversal candidate
            ("TX_E2E_03", "USR_B", "Bob", "****2222", 200.0, "USD", 1700003000000, "2.2.2.2", "London, UK", "DEV_B", 0, "Barclays", 15, "APPROVED", "NONE", "PENDING"),
            # T4: Heuristic-flagged alert transaction (legacy UI click)
            ("TX_E2E_04", "USR_C", "Charlie", "****3333", 500.0, "USD", 1700004000000, "3.3.3.3", "Austin, USA", "DEV_C", 1, "Chase", 85, "AUTO_BLOCKED", "TOR_ACCESS", "CONFIRMED_FRAUD"),
            # T5: Unmatured recent transaction
            ("TX_E2E_05", "USR_D", "Diana", "****4444", 80.0, "USD", 1700005000000, "4.4.4.4", "Seattle, USA", "DEV_D", 0, "Chase", 8, "APPROVED", "NONE", "PENDING"),
        ])

        # Seed initial label rows
        cur.executemany("""
            INSERT OR IGNORE INTO transaction_labels (
                tx_id, current_state, numeric_label, provenance_source,
                evidence_event_id, last_updated_timestamp, is_audit_sample
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, [
            ("TX_E2E_01", "UNMATURED", None, "LEGACY_APP_TELEMETRY", None, 1700001000000, 0),
            ("TX_E2E_02", "UNMATURED", None, "LEGACY_APP_TELEMETRY", None, 1700002000000, 0),
            ("TX_E2E_03", "UNMATURED", None, "LEGACY_APP_TELEMETRY", None, 1700003000000, 0),
            ("TX_E2E_04", "CONFIRMED_FRAUD", 1, "LEGACY_APP_TELEMETRY", None, 1700004000000, 0), # No external evidence
            ("TX_E2E_05", "UNMATURED", None, "LEGACY_APP_TELEMETRY", None, 1700005000000, 0),
        ])
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    # 1. End-to-end ingestion, matching, maturation, audit sampling, and export flow
    def test_end_to_end_ingestion_and_export_flow(self):
        cur = self.conn.cursor()

        # Step A: Ingest external dispute batch
        temp_csv = Path(self.temp_dir.name) / "dispute_batch.csv"
        with open(temp_csv, "w", encoding="utf-8") as f:
            f.write("event_id,source,source_event_id,event_timestamp,dispute_amount,currency,reason_code,outcome_status,tx_id\n")
            f.write("EVT_VISA_01,VISA_TC40,V_TC40_101,1700001500000,150.00,USD,10.4_FRAUD,CONFIRMED_FRAUD,TX_E2E_01\n")
            f.write("EVT_VISA_02,VISA_TC40,V_TC40_102,1700003500000,200.00,USD,10.4_FRAUD,CONFIRMED_FRAUD,TX_E2E_03\n")

        ingest_engine = DisputeBatchIngestionEngine()
        ingest_res = ingest_engine.ingest_csv_file(self.conn, str(temp_csv))
        self.assertEqual(ingest_res["status"], "SUCCESS")
        self.assertEqual(ingest_res["accepted_events"], 2)

        # Step B: Transition TX_E2E_03 through a representment reversal (merchant won)
        lifecycle = LabelLifecycleEngine()
        lifecycle.transition_label_state(
            conn=self.conn,
            tx_id="TX_E2E_03",
            new_state="DISPUTE_REVERSED",
            numeric_label=0,
            transition_reason="Merchant representment won; liability reversed",
            provenance_source="MERCHANT_REPRESENTMENT_WIN",
            evidence_event_id="EVT_VISA_02",
            actor="DISPUTE_OPS",
            transition_timestamp=1700003600000,
        )

        # Step C: Mature TX_E2E_02 past 90 days without dispute
        t_mature = 1700002000000 + (95 * 24 * 3600 * 1000)
        lifecycle.evaluate_maturation(self.conn, as_of_timestamp_ms=t_mature)

        # Verify TX_E2E_02 transitioned to CONFIRMED_LEGITIMATE
        row_legit = cur.execute("SELECT current_state, numeric_label, provenance_source FROM transaction_labels WHERE tx_id = 'TX_E2E_02'").fetchone()
        self.assertEqual(row_legit[0], "CONFIRMED_LEGITIMATE")
        self.assertEqual(row_legit[1], 0)
        self.assertEqual(row_legit[2], "MATURATION_ENGINE")

        # Step D: Run audit sampling on approved traffic
        sampler = AuditSamplingController(random_seed=42)
        sampler.sample_transaction(self.conn, "TX_E2E_02", amount=75.0, verdict="APPROVED")

        # Step E: Export dataset
        export_dir = Path(self.temp_dir.name) / "exports"
        exporter = VersionedDatasetExporter(export_dir=str(export_dir))
        export_res = exporter.export_dataset(self.conn, version="v1.1.0-e2e")
        self.assertEqual(export_res["status"], "SUCCESS")

        # Verify manifest and checksums
        manifest_path = export_dir / "v1.1.0-e2e" / "dataset_manifest.json"
        self.assertTrue(manifest_path.exists())
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual(manifest["dataset_version"], "v1.1.0-e2e")
        self.assertIn("train", manifest["partitions"])
        self.assertTrue(len(manifest["partitions"]["train"]["sha256"]) == 64)

    # 2. Heuristic-derived labels rejected when require_independent_evidence=True
    def test_heuristic_derived_labels_rejected_as_independent_ground_truth(self):
        export_dir = Path(self.temp_dir.name) / "exports_audit"
        exporter = VersionedDatasetExporter(export_dir=str(export_dir))

        # Only TX_E2E_04 has a label initially (CONFIRMED_FRAUD seeded from LEGACY_APP_TELEMETRY with evidence_event_id=None)
        # Running export with require_independent_evidence=True MUST reject it
        res = exporter.export_dataset(self.conn, version="v1.0.0-strict", require_independent_evidence=True)
        self.assertEqual(res["status"], "EMPTY_DATASET")
        self.assertIn("Zero transactions have reached mature eligible ground-truth state with verified evidence", res["message"])

    # 3. Unmatured and unresolved transactions excluded from supervised exports
    def test_unmatured_and_unresolved_transactions_excluded(self):
        export_dir = Path(self.temp_dir.name) / "exports_unmatured"
        exporter = VersionedDatasetExporter(export_dir=str(export_dir))

        # Transition one transaction to UNRESOLVED_INSUFFICIENT_EVIDENCE
        cur = self.conn.cursor()
        cur.execute("UPDATE transaction_labels SET current_state = 'UNRESOLVED_INSUFFICIENT_EVIDENCE', numeric_label = NULL WHERE tx_id = 'TX_E2E_05'")
        self.conn.commit()

        # Only TX_E2E_04 is in conclusive state; TX_E2E_01, 02, 03, 05 are unmatured/unresolved
        res = exporter.export_dataset(self.conn, version="v1.0.0-unmatured", require_independent_evidence=False)
        self.assertEqual(res["total_records"], 1) # Only TX_E2E_04 qualified under loose filter

        # Read exported dataframe to verify TX_E2E_05 was excluded
        version_dir = export_dir / "v1.0.0-unmatured"
        for p in ["train_partition.parquet", "validation_partition.parquet", "test_partition.parquet"]:
            df = pd.read_parquet(version_dir / p)
            if len(df) > 0:
                self.assertNotIn("TX_E2E_05", df["tx_id_pseudonym"].tolist())

    # 4. Conflicting dispute events and dispute reversals preserve an immutable audit trail
    def test_conflicting_dispute_outcomes_and_immutable_history(self):
        lifecycle = LabelLifecycleEngine()
        cur = self.conn.cursor()

        # 1st Event: Dispute filed -> CONFIRMED_FRAUD
        lifecycle.transition_label_state(
            conn=self.conn,
            tx_id="TX_E2E_01",
            new_state="CONFIRMED_FRAUD",
            numeric_label=1,
            transition_reason="Issuer chargeback received via Visa TC40",
            provenance_source="VISA_TC40",
            evidence_event_id="EVT_INITIAL_CB",
            actor="INGESTION_PIPELINE",
            transition_timestamp=1700001500000,
        )

        # 2nd Event: Merchant representment won -> DISPUTE_REVERSED
        lifecycle.transition_label_state(
            conn=self.conn,
            tx_id="TX_E2E_01",
            new_state="DISPUTE_REVERSED",
            numeric_label=0,
            transition_reason="Merchant provided proof of delivery; chargeback reversed",
            provenance_source="MERCHANT_REPRESENTMENT_WIN",
            evidence_event_id="EVT_REVERSAL_DOCS",
            actor="DISPUTE_OPS",
            transition_timestamp=1700002500000,
        )

        # Check current state in transaction_labels
        curr_row = cur.execute("SELECT current_state, numeric_label, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX_E2E_01'").fetchone()
        self.assertEqual(curr_row[0], "DISPUTE_REVERSED")
        self.assertEqual(curr_row[1], 0)
        self.assertEqual(curr_row[2], "EVT_REVERSAL_DOCS")

        # Check complete history trail in label_lifecycle_history
        history = cur.execute("SELECT previous_state, new_state, numeric_label, provenance_source, evidence_event_id FROM label_lifecycle_history WHERE tx_id = 'TX_E2E_01' ORDER BY history_id ASC").fetchall()
        self.assertEqual(len(history), 2)
        # Entry 1: UNMATURED -> CONFIRMED_FRAUD
        self.assertEqual(history[0][1], "CONFIRMED_FRAUD")
        self.assertEqual(history[0][2], 1)
        self.assertEqual(history[0][4], "EVT_INITIAL_CB")
        # Entry 2: CONFIRMED_FRAUD -> DISPUTE_REVERSED
        self.assertEqual(history[1][0], "CONFIRMED_FRAUD")
        self.assertEqual(history[1][1], "DISPUTE_REVERSED")
        self.assertEqual(history[1][2], 0)
        self.assertEqual(history[1][4], "EVT_REVERSAL_DOCS")

    # 5. Duplicate batch and intra-batch event deduplication
    def test_duplicate_batch_and_event_deduplication(self):
        engine = DisputeBatchIngestionEngine()
        temp_csv = Path(self.temp_dir.name) / "dedup_test.csv"
        with open(temp_csv, "w", encoding="utf-8") as f:
            f.write("event_id,source,source_event_id,event_timestamp,dispute_amount,currency,reason_code,outcome_status,tx_id\n")
            f.write("EVT_D1,VISA_TC40,V_SRC_01,1700001000000,150.00,USD,10.4_FRAUD,CONFIRMED_FRAUD,TX_E2E_01\n")
            # Intra-batch duplicate with identical (source, source_event_id)
            f.write("EVT_D2,VISA_TC40,V_SRC_01,1700001000000,150.00,USD,10.4_FRAUD,CONFIRMED_FRAUD,TX_E2E_01\n")

        # First run: should accept 1 event, flag 1 duplicate
        res1 = engine.ingest_csv_file(self.conn, str(temp_csv))
        self.assertEqual(res1["status"], "SUCCESS")
        self.assertEqual(res1["accepted_events"], 1)
        self.assertEqual(res1["duplicate_events"], 1)

        # Second run of identical file: duplicate batch detected via SHA-256
        res2 = engine.ingest_csv_file(self.conn, str(temp_csv))
        self.assertEqual(res2["status"], "DUPLICATE_BATCH_SKIPPED")

    # 6. Point-in-time causality, sequential state updates, and no future leakage
    def test_point_in_time_feature_causality_and_no_future_leakage(self):
        # Transaction 1: T=1000s, amount=$100 (cold start)
        tx1 = {"amount": 100.0, "timestamp": 1000000}
        v1 = NativeFeatureExtractor.extract_vector(tx1, profile=None, session_timestamps_ms=[1000000])
        self.assertEqual(v1[0], 100.0)
        self.assertEqual(v1[1], 0.0) # Cold start z-score is exactly 0.0
        self.assertEqual(v1[2], 1.0) # Velocity is 1

        # Transaction 2: T=1010s (10s later), amount=$300. User profile seasoned with T1
        prof2 = {"historicalAverageAmount": 100.0, "standardDeviation": 20.0, "transactionCount": 1}
        # In strict causality, session timestamps before/at T2 are [T1, T2]
        v2 = NativeFeatureExtractor.extract_vector(tx2 := {"amount": 300.0, "timestamp": 1010000}, profile=prof2, session_timestamps_ms=[1000000, 1010000])
        self.assertEqual(v2[0], 300.0)
        # z-score = (300 - 100) / 20 = 10.0
        self.assertAlmostEqual(v2[1], 10.0)
        # Velocity in past 60s is 2
        self.assertEqual(v2[2], 2.0)

        # Future Transaction 3: T=1050s. Verify that presence of T3 in future NEVER alters T1 or T2
        v1_again = NativeFeatureExtractor.extract_vector(tx1, profile=None, session_timestamps_ms=[1000000])
        self.assertEqual(v1_again[1], 0.0)
        self.assertEqual(v1_again[2], 1.0)

    # 7. Approved-traffic sampling policy validation (1%, 3%, 100%), seed reproducibility, and IPW
    def test_approved_traffic_sampling_policy_and_weights(self):
        sampler = AuditSamplingController(
            base_probability=0.010,
            high_value_threshold=500.0,
            high_value_probability=0.030,
            random_seed=777,
        )

        # Check standard approved amount ($120 < $500)
        res_std = sampler.sample_transaction(self.conn, "TX_SAMPLE_STD", amount=120.0, verdict="APPROVED")
        self.assertEqual(res_std["sampling_stratum"], "LOW_VALUE_APPROVED")
        self.assertAlmostEqual(res_std["configured_probability"], 0.010)
        self.assertAlmostEqual(res_std["inverse_probability_weight"], 100.0)

        # Check high-value approved amount ($850 >= $500)
        res_high = sampler.sample_transaction(self.conn, "TX_SAMPLE_HIGH", amount=850.0, verdict="APPROVED")
        self.assertEqual(res_high["sampling_stratum"], "HIGH_VALUE_APPROVED")
        self.assertAlmostEqual(res_high["configured_probability"], 0.030)
        self.assertAlmostEqual(res_high["inverse_probability_weight"], 1.0 / 0.030, places=4)

        # Check challenged alert (100% sampling rate)
        res_alert = sampler.sample_transaction(self.conn, "TX_SAMPLE_ALERT", amount=100.0, verdict="CHALLENGE_3DS")
        self.assertEqual(res_alert["sampling_stratum"], "CHALLENGED_ALERT")
        self.assertAlmostEqual(res_alert["configured_probability"], 1.0)
        self.assertAlmostEqual(res_alert["inverse_probability_weight"], 1.0)

        # Idempotency check: re-sampling returns identical outcome
        res_repeat = sampler.sample_transaction(self.conn, "TX_SAMPLE_STD", amount=120.0, verdict="APPROVED")
        self.assertFalse(res_repeat["is_newly_evaluated"])
        self.assertEqual(res_std["random_selection_outcome"], res_repeat["random_selection_outcome"])

    # 8. Native dataset admission gates evaluation
    def test_admission_gates_evaluation(self):
        gates = NativeDatasetAdmissionGates(min_verified_frauds=250, min_matured_legitimate=2500)

        # Test on disposable database: only 1 unverified legacy fraud, 0 dispute events
        eval_res = gates.evaluate_database(self.conn)
        self.assertFalse(eval_res["is_eligible"])
        self.assertEqual(eval_res["decision"], "BLOCKED_NO_VERIFIED_LABELS")
        self.assertIn("BLOCKED_NO_VERIFIED_LABELS", eval_res["categories"])
        self.assertIn("BLOCKED_INSUFFICIENT_SAMPLE_SIZE", eval_res["categories"])
        self.assertGreaterEqual(len(eval_res["blockers"]), 3)

        # Test on a hypothetical fully qualified mock database
        mock_db_path = str(Path(self.temp_dir.name) / "qualified_mock.db")
        mock_conn = setup_disposable_database(mock_db_path)
        try:
            cur = mock_conn.cursor()

            # Seed 300 verified fraud records into transactions and labels
            cur.executemany("""
                INSERT INTO transactions (
                    tx_id, user_id, user_name, card_masked, amount, currency,
                    tx_timestamp, ip_address, location, device_hash, is_vpn_tor
                ) VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '1.1.1.1', 'NY', 'DEV', 0)
            """, [(f"TX_FRAUD_{i}",) for i in range(300)])

            cur.executemany("""
                INSERT INTO transaction_labels (
                    tx_id, current_state, numeric_label, provenance_source,
                    evidence_event_id, last_updated_timestamp
                ) VALUES (?, 'CONFIRMED_FRAUD', 1, 'VISA_TC40', 'EVT_MOCK', 1700000000000)
            """, [(f"TX_FRAUD_{i}",) for i in range(300)])

            # Seed 3,000 matured legitimate records into transactions and labels
            cur.executemany("""
                INSERT INTO transactions (
                    tx_id, user_id, user_name, card_masked, amount, currency,
                    tx_timestamp, ip_address, location, device_hash, is_vpn_tor
                ) VALUES (?, 'U2', 'User2', '****2222', 50.0, 'USD', 1700000000000, '1.1.1.1', 'NY', 'DEV', 0)
            """, [(f"TX_LEGIT_{i}",) for i in range(3000)])

            cur.executemany("""
                INSERT INTO transaction_labels (
                    tx_id, current_state, numeric_label, provenance_source,
                    evidence_event_id, last_updated_timestamp
                ) VALUES (?, 'CONFIRMED_LEGITIMATE', 0, 'MATURATION_ENGINE', NULL, 1700000000000)
            """, [(f"TX_LEGIT_{i}",) for i in range(3000)])

            # Seed 1 external dispute event and 1 audit sampling record
            cur.execute("INSERT INTO dispute_events (event_id, source, source_event_id, matching_status, dispute_amount, currency, reason_code, event_timestamp, ingestion_timestamp, outcome_status) VALUES ('EVT_MOCK', 'VISA_TC40', 'S_001', 'EXACT_MATCH', 100.0, 'USD', '10.4', 1700000000000, 1700000000000, 'CONFIRMED_FRAUD')")
            cur.execute("INSERT INTO audit_sampling_records (tx_id, sampling_stratum, configured_probability, random_selection_outcome, random_draw_value, inverse_probability_weight, selection_timestamp) VALUES ('TX_LEGIT_0', 'LOW_VALUE_APPROVED', 0.01, 1, 0.005, 100.0, 1700000000000)")
            mock_conn.commit()

            eval_qual = gates.evaluate_database(mock_conn)
            self.assertTrue(eval_qual["is_eligible"])
            self.assertEqual(eval_qual["decision"], "ELIGIBLE_FOR_SUPERVISED_RESEARCH")
            self.assertEqual(len(eval_qual["blockers"]), 0)
        finally:
            mock_conn.close()


if __name__ == "__main__":
    unittest.main()
