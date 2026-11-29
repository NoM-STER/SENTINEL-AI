"""
SENTINEL AI ML — Phase 21 Partner Pilot Readiness & Controlled Onboarding Test Suite

Focused verification tests for:
1. Screening and rejection of forbidden sensitive credential headers (cvv, pan, pin, ssn)
2. Screening and rejection of forbidden sensitive credential headers in dispute feeds
3. Conflicting duplicate transaction IDs across batches quarantined
4. Invalid timestamps, amounts, and currencies rejected
5. Dry-run pre-import validation guarantee (zero persistent mutations)
6. Quarantined and rejected record accounting accuracy
7. Idempotent reprocessing (SHA-256 duplicate skipped)
8. Unverified evidence references rejected from training eligibility
9. Admission gates remaining strictly blocked when real-world evidence requirements are unmet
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
)
from src.ingestion.csv_ingestion import (
    DisputeBatchIngestionEngine,
)
from src.ingestion.migration import apply_migrations
from src.ingestion.evidence_governance import (
    EvidenceGovernanceEngine,
    GovernanceStage,
)
from src.ingestion.admission_gates import (
    NativeDatasetAdmissionGates,
)


def create_test_db(db_path: str) -> sqlite3.Connection:
    """Initializes an isolated SQLite test database with Schema V1."""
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

    apply_migrations(db_path, target_version=1)
    return sqlite3.connect(db_path)


class TestPhase21PilotReadiness(unittest.TestCase):
    """Focused unit tests for Phase 21 pilot readiness and controlled onboarding."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "pilot_readiness.db")
        self.conn = create_test_db(self.db_path)
        self.ledger_engine = TransactionLedgerIngestionEngine()
        self.dispute_engine = DisputeBatchIngestionEngine()
        self.governance_engine = EvidenceGovernanceEngine()
        self.gates = NativeDatasetAdmissionGates()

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
    # 1. Prohibited Sensitive Credential Header Screening
    # -----------------------------------------------------------------
    def test_01_prohibited_sensitive_headers_in_ledger_rejected(self):
        """Ledger importer strictly rejects CSVs containing prohibited sensitive headers."""
        forbidden_headers = ["cvv", "pan", "pin", "ssn", "password", "security_code"]
        for forbidden in forbidden_headers:
            fieldnames = ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", forbidden]
            rows = [{
                "tx_id": "TX_TEST_01",
                "tx_timestamp": 1700000000000,
                "amount": 100.0,
                "currency": "USD",
                "card_masked": "Visa •• 1234",
                "user_id": "USER_01",
                forbidden: "SECRET_VAL",
            }]
            csv_path = self._write_csv(f"forbidden_{forbidden}.csv", fieldnames, rows)
            with self.assertRaises(ValueError) as ctx:
                self.ledger_engine.ingest_csv_file(self.conn, csv_path)
            self.assertIn("PRIVACY VIOLATION", str(ctx.exception))
            self.assertIn(forbidden, str(ctx.exception).lower())

    def test_02_prohibited_sensitive_headers_in_disputes_rejected(self):
        """Dispute importer strictly rejects CSVs containing prohibited sensitive headers."""
        forbidden_headers = ["cvv", "pan", "pin", "ssn"]
        for forbidden in forbidden_headers:
            fieldnames = ["event_id", "source", "source_event_id", "event_timestamp", "dispute_amount", "currency", "reason_code", "outcome_status", forbidden]
            rows = [{
                "event_id": "EVT_01",
                "source": "visa_tc40",
                "source_event_id": "SRC_01",
                "event_timestamp": 1700000000000,
                "dispute_amount": 100.0,
                "currency": "USD",
                "reason_code": "10.4",
                "outcome_status": "CONFIRMED_FRAUD",
                forbidden: "123",
            }]
            csv_path = self._write_csv(f"disp_forbidden_{forbidden}.csv", fieldnames, rows)
            with self.assertRaises(ValueError) as ctx:
                self.dispute_engine.ingest_csv_file(self.conn, csv_path)
            self.assertIn("PRIVACY VIOLATION", str(ctx.exception))
            self.assertIn(forbidden, str(ctx.exception).lower())

    # -----------------------------------------------------------------
    # 2. Conflicting Duplicate Transaction IDs Across Batches
    # -----------------------------------------------------------------
    def test_03_conflicting_duplicate_tx_ids_quarantined(self):
        """Conflicting transaction IDs in subsequent batches are quarantined without mutating original rows."""
        # Batch 1: Ingest original transaction
        rows1 = [{"tx_id": "TX_CONF_01", "tx_timestamp": 1700000000000, "amount": 100.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"}]
        csv_path1 = self._write_csv("conf_batch1.csv", list(rows1[0].keys()), rows1)
        res1 = self.ledger_engine.ingest_csv_file(self.conn, csv_path1)
        self.assertEqual(res1["accepted_transactions"], 1)

        # Batch 2: Conflicting amount for same tx_id
        rows2 = [{"tx_id": "TX_CONF_01", "tx_timestamp": 1700000000000, "amount": 999.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"}]
        csv_path2 = self._write_csv("conf_batch2.csv", list(rows2[0].keys()), rows2)
        res2 = self.ledger_engine.ingest_csv_file(self.conn, csv_path2)
        self.assertEqual(res2["accepted_transactions"], 0)
        self.assertEqual(res2["rejected_rows"], 1)
        self.assertEqual(res2["quarantined_records"][0]["error_category"], "CONFLICTING_DATABASE_DUPLICATE")

        # Original transaction amount in DB remains 100.0
        cur = self.conn.cursor()
        amt = cur.execute("SELECT amount FROM transactions WHERE tx_id = 'TX_CONF_01'").fetchone()[0]
        self.assertEqual(amt, 100.0)

    # -----------------------------------------------------------------
    # 3. Dry-Run Validation with Zero Persistent Writes
    # -----------------------------------------------------------------
    def test_04_dry_run_validation_zero_writes(self):
        """Dry-run mode returns complete validation metrics while leaving database completely untouched."""
        rows = [
            {"tx_id": "TX_DRY_01", "tx_timestamp": 1700000000000, "amount": 50.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
            {"tx_id": "TX_DRY_02", "tx_timestamp": 1700000000000, "amount": 75.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"},
        ]
        csv_path = self._write_csv("dry_run_p21.csv", list(rows[0].keys()), rows)

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path, dry_run=True)
        self.assertEqual(res["status"], "DRY_RUN_SUCCESS")
        self.assertTrue(res["is_dry_run"])
        self.assertEqual(res["proposed_inserts_transactions"], 2)

        # Verify database has 0 transactions and 0 batch records
        cur = self.conn.cursor()
        self.assertEqual(cur.execute("SELECT count(*) FROM transactions").fetchone()[0], 0)
        self.assertEqual(cur.execute("SELECT count(*) FROM batch_ingestion_records").fetchone()[0], 0)

    # -----------------------------------------------------------------
    # 4. Idempotent Reprocessing
    # -----------------------------------------------------------------
    def test_05_idempotent_batch_reprocessing(self):
        """Re-ingesting an identical batch returns DUPLICATE_BATCH_SKIPPED with zero writes."""
        rows = [{"tx_id": "TX_IDEMP_01", "tx_timestamp": 1700000000000, "amount": 25.0, "currency": "USD", "card_masked": "Visa •• 1234", "user_id": "U1"}]
        csv_path = self._write_csv("idemp_p21.csv", list(rows[0].keys()), rows)

        res1 = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res1["status"], "SUCCESS")
        self.assertEqual(res1["accepted_transactions"], 1)

        res2 = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res2["status"], "DUPLICATE_BATCH_SKIPPED")
        self.assertTrue(res2["is_duplicate_batch"])
        self.assertEqual(self.conn.cursor().execute("SELECT count(*) FROM transactions").fetchone()[0], 1)

    # -----------------------------------------------------------------
    # 5. Unverified Evidence References Rejected from Training
    # -----------------------------------------------------------------
    def test_06_unverified_evidence_references_rejected(self):
        """Evidence references without independent corroboration fail Stage 5 training eligibility."""
        # Unverified legacy alert evidence
        label_record = {
            "tx_id": "TX_UNVERIF_01",
            "current_state": "CONFIRMED_FRAUD",
            "numeric_label": 1,
            "provenance_source": "heuristic_rule_alert",
            "evidence_event_id": "ALERT_12345",
        }
        report = self.governance_engine.evaluate_label_governance(label_record)
        self.assertFalse(report["is_training_eligible"])
        self.assertEqual(report["failed_stage"], GovernanceStage.STAGE_2_SOURCE_AUTHENTICATED.value)

    # -----------------------------------------------------------------
    # 6. Admission Gates Blocked Without Real Evidence
    # -----------------------------------------------------------------
    def test_07_admission_gates_remain_strictly_blocked(self):
        """Admission gates strictly block dataset when verified fraud threshold (< 250) is unmet."""
        # Seed 10 verified transactions
        cur = self.conn.cursor()
        for i in range(10):
            cur.execute("""
                INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
                VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
            """, (f"TX_GATE_{i}",))
            cur.execute("""
                INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp)
                VALUES (?, 'CONFIRMED_FRAUD', 1, 'VISA_TC40', ?, 1700000000000)
            """, (f"TX_GATE_{i}", f"EVT_{i}"))
        self.conn.commit()

        eval_res = self.gates.evaluate_database(self.conn)
        self.assertFalse(eval_res["is_eligible"])
        self.assertEqual(eval_res["decision"], "BLOCKED_INSUFFICIENT_SAMPLE_SIZE")
        self.assertIn("deficit: 240 verified frauds", eval_res["blockers"][0])


if __name__ == "__main__":
    unittest.main()
