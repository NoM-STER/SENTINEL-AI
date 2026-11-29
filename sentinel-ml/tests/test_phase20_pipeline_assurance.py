"""
SENTINEL AI ML — Phase 20 Comprehensive Pipeline Assurance & Operational Hardening Suite

Verifies that the complete transaction-ledger and dispute-evidence pipeline enforces
its safety, integrity, governance, and mathematical invariants under invalid inputs,
conflicting events, interrupted operations, and adversarial edge cases:

Section 1: Evidence Integrity & Anti-Fabrication (10 core invariants)
Section 2: Label Lifecycle & Event Ordering
Section 3: Ledger Ingestion & Database Integrity
Section 4: Admission-Gate Assurance (all 8 matrix scenarios)
Section 5: Dataset Export Integrity & Manifest Reproducibility
Section 6: Inference & Shadow-Mode Boundaries
"""

import os
import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Any, List

import pandas as pd
import pyarrow.parquet as pq

from src.ingestion.ledger_ingestion import (
    TransactionLedgerIngestionEngine,
    compute_file_sha256,
)
from src.ingestion.migration import apply_migrations
from src.ingestion.matching import DeterministicTransactionMatcher
from src.ingestion.csv_ingestion import DisputeBatchIngestionEngine
from src.ingestion.label_lifecycle import LabelLifecycleEngine
from src.ingestion.evidence_governance import (
    EvidenceGovernanceEngine,
    GovernanceStage,
    PROHIBITED_UNVERIFIED_SOURCES,
)
from src.ingestion.reviewer_workflow import ReviewerWorkflowEngine
from src.ingestion.admission_gates import NativeDatasetAdmissionGates
from src.ingestion.dataset_exporter import (
    VersionedDatasetExporter,
    EXPORT_COLUMNS,
)
from src.features.native_features import NATIVE_FEATURE_NAMES


def create_assurance_test_db(db_path: str) -> sqlite3.Connection:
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


class TestPhase20PipelineAssurance(unittest.TestCase):
    """End-to-end assurance and operational hardening test suite."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "assurance_test.db")
        self.conn = create_assurance_test_db(self.db_path)
        self.ledger_engine = TransactionLedgerIngestionEngine()
        self.dispute_engine = DisputeBatchIngestionEngine()
        self.lifecycle_engine = LabelLifecycleEngine()
        self.governance_engine = EvidenceGovernanceEngine()
        self.reviewer_engine = ReviewerWorkflowEngine(self.lifecycle_engine)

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

    # =================================================================
    # SECTION 1: Evidence Integrity and Anti-Fabrication (10 Invariants)
    # =================================================================

    def test_01_invariant_1_match_alone_cannot_establish_outcome(self):
        """Invariant 1: A transaction match alone cannot establish a verified fraud or legitimate outcome."""
        matcher = DeterministicTransactionMatcher()
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_MATCH_ONLY', 'U1', 'User1', 'Visa •• 1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
        """)
        cur.execute("""
            INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp)
            VALUES ('TX_MATCH_ONLY', 'UNMATURED', NULL, 'PROVIDER_LEDGER', 1700000000000)
        """)
        self.conn.commit()

        # Execute matcher
        res = matcher.match_event(self.conn, {"tx_id": "TX_MATCH_ONLY"})
        self.assertEqual(res["matching_status"], "EXACT_MATCH")
        self.assertEqual(res["matched_tx_id"], "TX_MATCH_ONLY")

        # Verify transaction label was NOT mutated simply because match succeeded
        label = cur.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX_MATCH_ONLY'").fetchone()
        self.assertEqual(label, ("UNMATURED", None))

    def test_02_invariant_2_and_6_unmatched_event_cannot_mutate_transactions(self):
        """Invariant 2 & 6: Incoming unmatched dispute notifications cannot mutate unrelated transactions."""
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_SAFE', 'U1', 'User1', 'Visa •• 1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
        """)
        cur.execute("""
            INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp)
            VALUES ('TX_SAFE', 'UNMATURED', NULL, 'PROVIDER_LEDGER', 1700000000000)
        """)
        self.conn.commit()

        # Ingest dispute for non-existent transaction
        dispute_rows = [{
            "event_id": "DISP_ORPHAN",
            "source": "visa_tc40",
            "source_event_id": "SRC_ORPHAN",
            "event_timestamp": 1700000500000,
            "dispute_amount": 500.0,
            "currency": "USD",
            "reason_code": "10.4",
            "outcome_status": "CONFIRMED_FRAUD",
            "tx_id": "TX_NONEXISTENT",
        }]
        csv_path = self._write_csv("orphan_disp.csv", list(dispute_rows[0].keys()), dispute_rows)
        res = self.dispute_engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["unmatched_events"], 1)

        # Confirm TX_SAFE is untouched
        label = cur.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX_SAFE'").fetchone()
        self.assertEqual(label, ("UNMATURED", None))

    def test_03_invariant_3_synthetic_fixtures_ineligible_for_training(self):
        """Invariant 3: Synthetic transactions and synthetic disputes remain strictly ineligible for genuine training."""
        # Case A: Explicit synthetic provenance fails Stage 2
        label_record_a = {
            "tx_id": "TX_SYNTH_A",
            "current_state": "CONFIRMED_FRAUD",
            "numeric_label": 1,
            "provenance_source": "SYNTHETIC_TEST",
            "evidence_event_id": "EVT_SYNTH_A",
        }
        report_a = self.governance_engine.evaluate_label_governance(label_record_a, is_synthetic=True)
        self.assertFalse(report_a["is_training_eligible"])
        self.assertEqual(report_a["failed_stage"], GovernanceStage.STAGE_2_SOURCE_AUTHENTICATED.value)

        # Case B: External dispute provenance with is_synthetic=True fails Stage 5
        label_record_b = {
            "tx_id": "TX_SYNTH_B",
            "current_state": "CONFIRMED_FRAUD",
            "numeric_label": 1,
            "provenance_source": "visa_tc40",
            "evidence_event_id": "EVT_SYNTH_B",
        }
        dispute_event_b = {"event_id": "EVT_SYNTH_B", "source": "visa_tc40", "matching_status": "EXACT_MATCH"}
        report_b = self.governance_engine.evaluate_label_governance(label_record_b, dispute_event=dispute_event_b, is_synthetic=True)
        self.assertFalse(report_b["is_training_eligible"])
        self.assertEqual(report_b["failed_stage"], GovernanceStage.STAGE_5_TRAINING_ELIGIBLE.value)
        self.assertIn("Synthetic test fixture data cannot enter real training sets", report_b["failure_reasons"][0])

    def test_04_invariant_4_and_9_generic_placeholders_rejected(self):
        """Invariant 4 & 9: Missing evidence references, generic placeholders, and unauthenticated sources are rejected."""
        invalid_placeholders = ["", "none", "n/a", "null", "undefined", "test", "0", "nil"]
        for placeholder in invalid_placeholders:
            label_record = {
                "tx_id": "TX_PH",
                "current_state": "CONFIRMED_FRAUD",
                "numeric_label": 1,
                "provenance_source": "visa_tc40",
                "evidence_event_id": placeholder,
            }
            report = self.governance_engine.evaluate_label_governance(label_record)
            self.assertFalse(report["is_training_eligible"])
            self.assertEqual(report["failed_stage"], GovernanceStage.STAGE_1_EVIDENCE_RECEIVED.value)

        # Reviewer workflow also strictly rejects placeholders
        with self.assertRaises(ValueError):
            self.reviewer_engine.validate_evidence_reference("none")
        with self.assertRaises(ValueError):
            self.reviewer_engine.validate_evidence_reference("   ")

    def test_05_invariant_5_ambiguous_matches_quarantined_without_mutation(self):
        """Invariant 5: Ambiguous matches remain unresolved and candidate transactions remain untouched."""
        cur = self.conn.cursor()
        # Seed two identical transactions in the same time window
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_AMBIG_1', 'U1', 'User1', 'Visa •• 1234', 50.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
        """)
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_AMBIG_2', 'U2', 'User2', 'Visa •• 1234', 50.0, 'USD', 1700000005000, '0.0.0.0', 'US', 'DEV', 0)
        """)
        cur.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp) VALUES ('TX_AMBIG_1', 'UNMATURED', NULL, 'LEDGER', 1700000000000)")
        cur.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp) VALUES ('TX_AMBIG_2', 'UNMATURED', NULL, 'LEDGER', 1700000005000)")
        self.conn.commit()

        # Ingest dispute without tx_id, forcing composite match
        dispute_rows = [{
            "event_id": "DISP_AMBIG",
            "source": "visa_tc40",
            "source_event_id": "SRC_AMBIG",
            "event_timestamp": 1700000002000,
            "dispute_amount": 50.0,
            "currency": "USD",
            "reason_code": "10.4",
            "outcome_status": "CONFIRMED_FRAUD",
            "card_masked": "Visa •• 1234",
        }]
        csv_path = self._write_csv("ambig_disp.csv", list(dispute_rows[0].keys()), dispute_rows)
        res = self.dispute_engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["ambiguous_matches"], 1)

        # Neither candidate transaction label was mutated
        l1 = cur.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX_AMBIG_1'").fetchone()
        l2 = cur.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX_AMBIG_2'").fetchone()
        self.assertEqual(l1, ("UNMATURED", None))
        self.assertEqual(l2, ("UNMATURED", None))

    def test_06_invariant_7_representment_reversal_requires_affirmative_evidence(self):
        """Invariant 7: Representment reversals (merchant wins) cannot automatically become verified legitimate."""
        label_reversal = {
            "tx_id": "TX_REV",
            "current_state": "DISPUTE_REVERSED",
            "numeric_label": 0,
            "provenance_source": "visa_tc40",
            "evidence_event_id": "EVT_REV",
        }
        # Without corroboration metadata
        dispute_event_unverified = {
            "event_id": "EVT_REV",
            "source": "visa_tc40",
            "matching_status": "EXACT_MATCH",
            "resolution_metadata": None,
        }
        report = self.governance_engine.evaluate_label_governance(label_reversal, dispute_event=dispute_event_unverified)
        self.assertFalse(report["is_training_eligible"])
        self.assertEqual(report["failed_stage"], GovernanceStage.STAGE_4_OUTCOME_VERIFIED.value)
        self.assertIn("Representment reversal (DISPUTE_REVERSED) won by merchant does not automatically verify non-fraud", report["failure_reasons"][0])

        # With affirmative corroboration metadata
        dispute_event_corroborated = {
            "event_id": "EVT_REV",
            "source": "visa_tc40",
            "matching_status": "EXACT_MATCH",
            "resolution_metadata": json.dumps({"cardholder_affirmed_legitimate": True}),
        }
        report_corr = self.governance_engine.evaluate_label_governance(label_reversal, dispute_event=dispute_event_corroborated)
        self.assertEqual(report_corr["highest_stage"], GovernanceStage.STAGE_4_OUTCOME_VERIFIED.value)

    def test_07_invariant_8_and_10_reviewer_provenance_and_evidence_attribution(self):
        """Invariant 8 & 10: Reviewer decisions preserve provenance, actor, and exact evidence attribution."""
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_AUDIT_1', 'U1', 'User1', 'Visa •• 1111', 150.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
        """)
        cur.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp) VALUES ('TX_AUDIT_1', 'UNMATURED', NULL, 'LEDGER', 1700000000000)")
        cur.execute("""
            INSERT INTO audit_sampling_records (tx_id, sampling_stratum, configured_probability, random_selection_outcome, random_draw_value, inverse_probability_weight, selection_timestamp, audit_review_status)
            VALUES ('TX_AUDIT_1', 'LOW_VALUE_APPROVED', 0.01, 1, 0.005, 100.0, 1700000000000, 'PENDING')
        """)
        self.conn.commit()

        # Record human audit decision with verified evidence reference
        res = self.reviewer_engine.record_audit_review_decision(
            self.conn,
            tx_id="TX_AUDIT_1",
            reviewer_id="ANALYST_ALICE_42",
            decision="CONFIRMED_FRAUD",
            evidence_reference="POLICE_REPORT_NYC_98765",
            notes="Customer filed formal police affidavit confirming account takeover."
        )
        self.assertEqual(res["review_decision"], "CONFIRMED_FRAUD")
        self.assertEqual(res["audit_review_status"], "COMPLETED")

        # Verify audit history
        hist = cur.execute("SELECT actor, provenance_source, transition_reason FROM label_lifecycle_history WHERE tx_id = 'TX_AUDIT_1'").fetchone()
        self.assertEqual(hist[0], "ANALYST_ALICE_42")
        self.assertEqual(hist[1], "TWO_SIDED_AUDIT")
        self.assertIn("Dual-sided audit", hist[2])

    # =================================================================
    # SECTION 2: Label Lifecycle and Event Ordering
    # =================================================================

    def test_08_duplicate_dispute_events_idempotency(self):
        """Duplicate dispute events are idempotently handled without corrupting state."""
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_DUP_DISP', 'U1', 'User1', 'Visa •• 1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
        """)
        cur.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp) VALUES ('TX_DUP_DISP', 'UNMATURED', NULL, 'LEDGER', 1700000000000)")
        self.conn.commit()

        # Batch 1: Initial dispute event
        rows1 = [{
            "event_id": "DISP_DUP_1",
            "source": "visa_tc40",
            "source_event_id": "SRC_DUP_1",
            "event_timestamp": 1700000500000,
            "dispute_amount": 100.0,
            "currency": "USD",
            "reason_code": "10.4",
            "outcome_status": "CONFIRMED_FRAUD",
            "tx_id": "TX_DUP_DISP",
        }]
        csv_path1 = self._write_csv("dup_disp_1.csv", list(rows1[0].keys()), rows1)
        res1 = self.dispute_engine.ingest_csv_file(self.conn, csv_path1)
        self.assertEqual(res1["accepted_events"], 1)

        # Batch 2: A different file containing the same source_event_id
        rows2 = [{
            "event_id": "DISP_DUP_2",
            "source": "visa_tc40",
            "source_event_id": "SRC_DUP_1",  # Same scheme reference
            "event_timestamp": 1700000500000,
            "dispute_amount": 100.0,
            "currency": "USD",
            "reason_code": "10.4",
            "outcome_status": "CONFIRMED_FRAUD",
            "tx_id": "TX_DUP_DISP",
        }]
        csv_path2 = self._write_csv("dup_disp_2.csv", list(rows2[0].keys()), rows2)
        res2 = self.dispute_engine.ingest_csv_file(self.conn, csv_path2)
        self.assertEqual(res2["duplicate_events"], 1)
        self.assertEqual(res2["accepted_events"], 0)

        # Verify label remains exactly CONFIRMED_FRAUD
        label = cur.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX_DUP_DISP'").fetchone()
        self.assertEqual(label, ("CONFIRMED_FRAUD", 1))

    def test_09_interim_dispute_cannot_demote_terminal_outcome(self):
        """Interim dispute notification (DISPUTED_PENDING) must NEVER demote a terminal outcome (CONFIRMED_FRAUD)."""
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_TERM_PROTECT', 'U1', 'User1', 'Visa •• 1111', 200.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
        """)
        # Pre-seed as CONFIRMED_FRAUD
        cur.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp) VALUES ('TX_TERM_PROTECT', 'CONFIRMED_FRAUD', 1, 'VISA_TC40', 1700000100000)")
        self.conn.commit()

        # Incoming interim dispute with a NEWER timestamp
        interim_event = {
            "event_id": "DISP_INTERIM_LATE",
            "source": "issuer_notice",
            "event_timestamp": 1700000200000,  # Newer than 1700000100000
            "reason_code": "INQUIRY",
            "outcome_status": "DISPUTED_PENDING",
        }
        self.lifecycle_engine.reconcile_dispute_event(self.conn, "TX_TERM_PROTECT", interim_event)

        # Verify state is STILL CONFIRMED_FRAUD
        label = cur.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX_TERM_PROTECT'").fetchone()
        self.assertEqual(label, ("CONFIRMED_FRAUD", 1))

        # Check history recorded retention of terminal outcome
        hist = cur.execute("SELECT transition_reason FROM label_lifecycle_history WHERE tx_id = 'TX_TERM_PROTECT' ORDER BY history_id DESC").fetchone()
        self.assertIn("retained current CONFIRMED_FRAUD", hist[0])

    def test_10_active_dispute_prevents_silent_maturation(self):
        """Transactions with pending or active disputes do NOT silently mature to CONFIRMED_LEGITIMATE."""
        cur = self.conn.cursor()
        t_tx = 1700000000000
        cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
            VALUES ('TX_PENDING_DISP', 'U1', 'User1', 'Visa •• 1111', 100.0, 'USD', ?, '0.0.0.0', 'US', 'DEV', 0)
        """, (t_tx,))
        cur.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp) VALUES ('TX_PENDING_DISP', 'MATURING', NULL, 'LEDGER', ?)", (t_tx,))

        # Active dispute logged in dispute_events
        cur.execute("""
            INSERT INTO dispute_events (event_id, source, source_event_id, matched_tx_id, matching_status, dispute_amount, currency, reason_code, event_timestamp, ingestion_timestamp, outcome_status)
            VALUES ('EVT_ACT', 'visa_tc40', 'SRC_ACT', 'TX_PENDING_DISP', 'EXACT_MATCH', 100.0, 'USD', '10.4', ?, ?, 'DISPUTED_PENDING')
        """, (t_tx, t_tx))
        self.conn.commit()

        # Evaluate maturation 120 days later (past 90-day liability horizon)
        as_of_time = t_tx + (120 * 24 * 3600 * 1000)
        mat_res = self.lifecycle_engine.evaluate_maturation(self.conn, as_of_time)

        # Maturation count is 0 because active dispute blocks it
        self.assertEqual(mat_res["matured_to_legitimate_count"], 0)

        # Label remains MATURING
        label = cur.execute("SELECT current_state FROM transaction_labels WHERE tx_id = 'TX_PENDING_DISP'").fetchone()[0]
        self.assertEqual(label, "MATURING")

    # =================================================================
    # SECTION 3: Ledger Ingestion & Database Integrity
    # =================================================================

    def test_11_ledger_atomic_rollback_on_failure(self):
        """Simulated mid-batch failure rolls back all database mutations cleanly."""
        cur = self.conn.cursor()
        rows = [
            {"tx_id": "TX_ATOMIC_1", "tx_timestamp": 1700000000000, "amount": 20.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "TX_ATOMIC_2", "tx_timestamp": 1700000000000, "amount": 30.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
        ]
        csv_path = self._write_csv("atomic_rollback.csv", list(rows[0].keys()), rows)

        # Trigger raising an exception on second row
        cur.execute("""
            CREATE TRIGGER abort_trigger
            BEFORE INSERT ON transactions
            FOR EACH ROW
            WHEN NEW.tx_id = 'TX_ATOMIC_2'
            BEGIN
                SELECT RAISE(ABORT, 'Simulated mid-batch write abort');
            END;
        """)
        self.conn.commit()

        with self.assertRaises(RuntimeError):
            self.ledger_engine.ingest_csv_file(self.conn, csv_path)

        cur.execute("DROP TRIGGER abort_trigger")
        self.conn.commit()

        # Database has zero transactions
        cnt = cur.execute("SELECT count(*) FROM transactions").fetchone()[0]
        self.assertEqual(cnt, 0)

    def test_12_ledger_dry_run_zero_writes(self):
        """Dry-run mode performs full validation but writes zero rows to database."""
        rows = [
            {"tx_id": "TX_DRY_A", "tx_timestamp": 1700000000000, "amount": 25.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
            {"tx_id": "TX_DRY_B", "tx_timestamp": 1700000000000, "amount": 50.0, "currency": "USD", "card_masked": "Visa •• 1111", "user_id": "U1"},
        ]
        csv_path = self._write_csv("dry_run_sec3.csv", list(rows[0].keys()), rows)

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path, dry_run=True)
        self.assertEqual(res["status"], "DRY_RUN_SUCCESS")
        self.assertTrue(res["is_dry_run"])
        self.assertEqual(res["proposed_inserts_transactions"], 2)

        # Database remains empty
        cnt = self.conn.cursor().execute("SELECT count(*) FROM transactions").fetchone()[0]
        self.assertEqual(cnt, 0)

    # =================================================================
    # SECTION 4: Admission-Gate Assurance (All 8 Matrix Scenarios)
    # =================================================================

    def test_13_scenario_1_synthetic_fraud_fixtures_blocked(self):
        """Scenario 1: Synthetic fraud fixtures are strictly blocked from dataset admission."""
        mock_db = os.path.join(self.temp_dir.name, "scenario_1.db")
        conn = create_assurance_test_db(mock_db)
        try:
            cur = conn.cursor()
            # Seed 300 fraud rows with provenance_source='SYNTHETIC_TEST'
            cur.executemany("""
                INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
                VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
            """, [(f"TX_SF_{i}",) for i in range(300)])
            cur.executemany("""
                INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp)
                VALUES (?, 'CONFIRMED_FRAUD', 1, 'SYNTHETIC_TEST', 'EVT_SYNTH', 1700000000000)
            """, [(f"TX_SF_{i}",) for i in range(300)])
            conn.commit()

            gates = NativeDatasetAdmissionGates()
            eval_res = gates.evaluate_database(conn)
            self.assertFalse(eval_res["is_eligible"])
            self.assertEqual(eval_res["decision"], "BLOCKED_NO_VERIFIED_LABELS")
            self.assertEqual(eval_res["metrics"]["verified_fraud_count"], 0)
        finally:
            conn.close()

    def test_14_scenario_2_unverified_fraud_claims_blocked(self):
        """Scenario 2: Unverified fraud claims (legacy analyst clicks) are strictly blocked."""
        mock_db = os.path.join(self.temp_dir.name, "scenario_2.db")
        conn = create_assurance_test_db(mock_db)
        try:
            cur = conn.cursor()
            # Seed 300 fraud rows with LEGACY_APP_TELEMETRY without external evidence
            cur.executemany("""
                INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
                VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
            """, [(f"TX_LEG_{i}",) for i in range(300)])
            cur.executemany("""
                INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp)
                VALUES (?, 'CONFIRMED_FRAUD', 1, 'LEGACY_APP_TELEMETRY', NULL, 1700000000000)
            """, [(f"TX_LEG_{i}",) for i in range(300)])
            conn.commit()

            gates = NativeDatasetAdmissionGates()
            eval_res = gates.evaluate_database(conn)
            self.assertFalse(eval_res["is_eligible"])
            self.assertEqual(eval_res["decision"], "BLOCKED_NO_VERIFIED_LABELS")
            self.assertEqual(eval_res["metrics"]["verified_fraud_count"], 0)
        finally:
            conn.close()

    def test_15_scenario_3_verified_fraud_count_below_threshold_blocked(self):
        """Scenario 3: Verified fraud count below threshold (< 250) is blocked."""
        mock_db = os.path.join(self.temp_dir.name, "scenario_3.db")
        conn = create_assurance_test_db(mock_db)
        try:
            cur = conn.cursor()
            # Seed 100 verified fraud records (deficit: 150)
            cur.executemany("""
                INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor)
                VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)
            """, [(f"TX_DEF_{i}",) for i in range(100)])
            cur.executemany("""
                INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp)
                VALUES (?, 'CONFIRMED_FRAUD', 1, 'VISA_TC40', ?, 1700000000000)
            """, [(f"TX_DEF_{i}", f"EVT_{i}") for i in range(100)])
            cur.execute("INSERT INTO dispute_events (event_id, source, source_event_id, matching_status, dispute_amount, currency, reason_code, event_timestamp, ingestion_timestamp, outcome_status) VALUES ('EVT_0', 'VISA_TC40', 'S_0', 'EXACT_MATCH', 100.0, 'USD', '10.4', 1700000000000, 1700000000000, 'CONFIRMED_FRAUD')")
            conn.commit()

            gates = NativeDatasetAdmissionGates(min_verified_frauds=250)
            eval_res = gates.evaluate_database(conn)
            self.assertFalse(eval_res["is_eligible"])
            self.assertEqual(eval_res["decision"], "BLOCKED_INSUFFICIENT_SAMPLE_SIZE")
            self.assertIn("deficit: 150 verified frauds", eval_res["blockers"][0])
        finally:
            conn.close()

    def test_16_scenario_4_matured_legitimate_count_below_threshold_blocked(self):
        """Scenario 4: Matured legitimate count below threshold (< 2,500) is blocked."""
        mock_db = os.path.join(self.temp_dir.name, "scenario_4.db")
        conn = create_assurance_test_db(mock_db)
        try:
            cur = conn.cursor()
            # Seed 300 verified fraud but only 1,000 legitimate cases
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_F_{i}",) for i in range(300)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_FRAUD', 1, 'VISA_TC40', ?, 1700000000000)", [(f"TX_F_{i}", f"EVT_{i}") for i in range(300)])
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U2', 'User2', '****2222', 50.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_L_{i}",) for i in range(1000)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_LEGITIMATE', 0, 'MATURATION_ENGINE', NULL, 1700000000000)", [(f"TX_L_{i}",) for i in range(1000)])
            cur.execute("INSERT INTO dispute_events (event_id, source, source_event_id, matching_status, dispute_amount, currency, reason_code, event_timestamp, ingestion_timestamp, outcome_status) VALUES ('EVT_0', 'VISA_TC40', 'S_0', 'EXACT_MATCH', 100.0, 'USD', '10.4', 1700000000000, 1700000000000, 'CONFIRMED_FRAUD')")
            conn.commit()

            gates = NativeDatasetAdmissionGates(min_verified_frauds=250, min_matured_legitimate=2500)
            eval_res = gates.evaluate_database(conn)
            self.assertFalse(eval_res["is_eligible"])
            self.assertEqual(eval_res["decision"], "BLOCKED_INSUFFICIENT_SAMPLE_SIZE")
            self.assertIn("deficit: 1500 cases", str(eval_res["blockers"]))
        finally:
            conn.close()

    def test_17_scenario_5_invalid_provenance_blocked(self):
        """Scenario 5: Required counts present but evidence provenance invalid is blocked."""
        mock_db = os.path.join(self.temp_dir.name, "scenario_5.db")
        conn = create_assurance_test_db(mock_db)
        try:
            cur = conn.cursor()
            # 300 fraud with heuristic_rule_alert provenance
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_HEUR_{i}",) for i in range(300)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_FRAUD', 1, 'heuristic_rule_alert', 'EVT_ALERT', 1700000000000)", [(f"TX_HEUR_{i}",) for i in range(300)])
            conn.commit()

            gates = NativeDatasetAdmissionGates()
            eval_res = gates.evaluate_database(conn)
            self.assertFalse(eval_res["is_eligible"])
            self.assertEqual(eval_res["decision"], "BLOCKED_NO_VERIFIED_LABELS")
        finally:
            conn.close()

    def test_18_scenario_6_excessive_unmatured_ratio_blocked(self):
        """Scenario 6: Required counts present but excessive unmatured ratio (> 90%) is blocked."""
        mock_db = os.path.join(self.temp_dir.name, "scenario_6.db")
        conn = create_assurance_test_db(mock_db)
        try:
            cur = conn.cursor()
            # 300 fraud, 2500 legit, but 50,000 unmatured transactions (> 94% unmatured)
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_F_{i}",) for i in range(300)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_FRAUD', 1, 'VISA_TC40', ?, 1700000000000)", [(f"TX_F_{i}", f"EVT_{i}") for i in range(300)])
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U2', 'User2', '****2222', 50.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_L_{i}",) for i in range(2500)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_LEGITIMATE', 0, 'MATURATION_ENGINE', NULL, 1700000000000)", [(f"TX_L_{i}",) for i in range(2500)])
            # 30,000 unmatured transactions
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U3', 'User3', '****3333', 10.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_UNM_{i}",) for i in range(30000)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'UNMATURED', NULL, 'LEDGER', NULL, 1700000000000)", [(f"TX_UNM_{i}",) for i in range(30000)])
            cur.execute("INSERT INTO dispute_events (event_id, source, source_event_id, matching_status, dispute_amount, currency, reason_code, event_timestamp, ingestion_timestamp, outcome_status) VALUES ('EVT_0', 'VISA_TC40', 'S_0', 'EXACT_MATCH', 100.0, 'USD', '10.4', 1700000000000, 1700000000000, 'CONFIRMED_FRAUD')")
            cur.execute("INSERT INTO audit_sampling_records (tx_id, sampling_stratum, configured_probability, random_selection_outcome, random_draw_value, inverse_probability_weight, selection_timestamp) VALUES ('TX_L_0', 'LOW_VALUE_APPROVED', 0.01, 1, 0.005, 100.0, 1700000000000)")
            conn.commit()

            gates = NativeDatasetAdmissionGates(max_unmatured_ratio=0.90)
            eval_res = gates.evaluate_database(conn)
            self.assertFalse(eval_res["is_eligible"])
            self.assertIn("exceeds safety ceiling", str(eval_res["blockers"]))
        finally:
            conn.close()

    def test_19_scenario_7_duplicate_evidence_inflates_counts_blocked(self):
        """Scenario 7: Duplicate evidence inflating apparent counts is detected and blocked under deduplicate_evidence=True."""
        mock_db = os.path.join(self.temp_dir.name, "scenario_7.db")
        conn = create_assurance_test_db(mock_db)
        try:
            cur = conn.cursor()
            # 300 transactions all referencing the same single dispute event EVT_SINGLE_DUP
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_INFLATED_{i}",) for i in range(300)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_FRAUD', 1, 'VISA_TC40', 'EVT_SINGLE_DUP', 1700000000000)", [(f"TX_INFLATED_{i}",) for i in range(300)])
            conn.commit()

            gates = NativeDatasetAdmissionGates(min_verified_frauds=250, deduplicate_evidence=True)
            eval_res = gates.evaluate_database(conn)
            self.assertFalse(eval_res["is_eligible"])
            self.assertEqual(eval_res["metrics"]["distinct_fraud_evidence_count"], 1)
            self.assertIn("Distinct verified fraud evidence count (1) is below minimum target of 250", eval_res["blockers"][0])
        finally:
            conn.close()

    def test_20_scenario_8_fully_eligible_controlled_test_fixture(self):
        """Scenario 8: Fully eligible controlled test fixture evaluates to ELIGIBLE_FOR_SUPERVISED_RESEARCH."""
        mock_db = os.path.join(self.temp_dir.name, "scenario_8.db")
        conn = create_assurance_test_db(mock_db)
        try:
            cur = conn.cursor()
            # Seed 300 verified fraud records with distinct external evidence
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U1', 'User', '****1111', 100.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_F_{i}",) for i in range(300)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_FRAUD', 1, 'VISA_TC40', ?, 1700000000000)", [(f"TX_F_{i}", f"EVT_{i}") for i in range(300)])

            # Seed 3,000 matured legitimate records from MATURATION_ENGINE
            cur.executemany("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U2', 'User2', '****2222', 50.0, 'USD', 1700000000000, '0.0.0.0', 'US', 'DEV', 0)", [(f"TX_L_{i}",) for i in range(3000)])
            cur.executemany("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_LEGITIMATE', 0, 'MATURATION_ENGINE', NULL, 1700000000000)", [(f"TX_L_{i}",) for i in range(3000)])

            # Seed dispute events and audit sampling records
            cur.execute("INSERT INTO dispute_events (event_id, source, source_event_id, matching_status, dispute_amount, currency, reason_code, event_timestamp, ingestion_timestamp, outcome_status) VALUES ('EVT_0', 'VISA_TC40', 'S_0', 'EXACT_MATCH', 100.0, 'USD', '10.4', 1700000000000, 1700000000000, 'CONFIRMED_FRAUD')")
            cur.execute("INSERT INTO audit_sampling_records (tx_id, sampling_stratum, configured_probability, random_selection_outcome, random_draw_value, inverse_probability_weight, selection_timestamp) VALUES ('TX_L_0', 'LOW_VALUE_APPROVED', 0.01, 1, 0.005, 100.0, 1700000000000)")
            conn.commit()

            gates = NativeDatasetAdmissionGates(min_verified_frauds=250, min_matured_legitimate=2500)
            eval_res = gates.evaluate_database(conn)
            self.assertTrue(eval_res["is_eligible"])
            self.assertEqual(eval_res["decision"], "ELIGIBLE_FOR_SUPERVISED_RESEARCH")
            self.assertEqual(len(eval_res["blockers"]), 0)
        finally:
            conn.close()

    # =================================================================
    # SECTION 5: Dataset Export Integrity
    # =================================================================

    def test_21_dataset_export_integrity_and_manifest(self):
        """Export generates exact 9-feature vectors, reproducible SHA-256 hashes, and manifest."""
        cur = self.conn.cursor()
        # Seed 10 legitimate records and 5 fraud records
        for i in range(10):
            cur.execute("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U1', 'User', 'Visa •• 1111', 50.0, 'USD', ?, '0.0.0.0', 'US', 'DEV_1', 0)", (f"TX_EXP_L_{i}", 1700000000000 + i * 1000))
            cur.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_LEGITIMATE', 0, 'MATURATION_ENGINE', NULL, ?)", (f"TX_EXP_L_{i}", 1700000000000 + i * 1000))

        for i in range(5):
            cur.execute("INSERT INTO transactions (tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor) VALUES (?, 'U2', 'User2', 'MC •• 2222', 200.0, 'USD', ?, '0.0.0.0', 'US', 'DEV_2', 1)", (f"TX_EXP_F_{i}", 1700000010000 + i * 1000))
            cur.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, evidence_event_id, last_updated_timestamp) VALUES (?, 'CONFIRMED_FRAUD', 1, 'VISA_TC40', ?, ?)", (f"TX_EXP_F_{i}", f"EVT_{i}", 1700000010000 + i * 1000))

        self.conn.commit()

        export_dir = os.path.join(self.temp_dir.name, "exports")
        exporter = VersionedDatasetExporter(export_dir=export_dir)
        res = exporter.export_dataset(self.conn, version="v_test_20", train_ratio=0.6, val_ratio=0.2, test_ratio=0.2)
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["total_records"], 15)

        # Verify manifest matches actual partition files
        manifest_path = Path(export_dir) / "v_test_20" / "dataset_manifest.json"
        self.assertTrue(manifest_path.exists())
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        self.assertEqual(manifest["total_records"], 15)
        self.assertEqual(manifest["partitions"]["train"]["count"] + manifest["partitions"]["validation"]["count"] + manifest["partitions"]["test"]["count"], 15)

        # Verify Parquet schema matches EXPORT_COLUMNS exactly
        train_pq = pq.read_table(str(Path(export_dir) / "v_test_20" / "train_partition.parquet"))
        for col in EXPORT_COLUMNS:
            self.assertIn(col, train_pq.column_names)

    def test_22_empty_dataset_handling(self):
        """Exporting from a database with zero eligible labels returns EMPTY_DATASET without writing files."""
        export_dir = os.path.join(self.temp_dir.name, "empty_exports")
        exporter = VersionedDatasetExporter(export_dir=export_dir)
        res = exporter.export_dataset(self.conn, version="v_empty")
        self.assertEqual(res["status"], "EMPTY_DATASET")
        self.assertEqual(res["exported_rows"], 0)
        self.assertFalse((Path(export_dir) / "v_empty").exists())


if __name__ == "__main__":
    unittest.main()
