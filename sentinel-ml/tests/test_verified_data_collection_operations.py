"""
Unit & Integration Tests for Verified Data Collection Operations (Phase 14)
Validates CSV dispute ingestion, sampling probabilities, inverse-probability weights,
reviewer decision workflows, evidence provenance enforcement, dispute reversals,
and operational reporting against Phase 11 admission gates.
"""

import os
import csv
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from src.ingestion.migration import apply_migrations, SCHEMA_V1_DDL
from src.ingestion.matching import DeterministicTransactionMatcher
from src.ingestion.label_lifecycle import LabelLifecycleEngine
from src.ingestion.audit_sampling import AuditSamplingController
from src.ingestion.csv_ingestion import DisputeBatchIngestionEngine, compute_file_sha256
from src.ingestion.admission_gates import NativeDatasetAdmissionGates
from src.ingestion.reviewer_workflow import ReviewerWorkflowEngine
from src.ingestion.operations_reporter import VerifiedDataOperationsReporter


class TestVerifiedDataCollectionOperations(unittest.TestCase):

    def setUp(self):
        """Creates an in-memory SQLite database initialized with Schema V1."""
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA user_version = 1")
        
        # Base Java application tables
        self.conn.execute("""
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
        self.conn.executescript(SCHEMA_V1_DDL)

        # Populate a small synthetic set of transactions
        # All test fixtures are synthetic and explicitly labeled as such
        self.cur = self.conn.cursor()
        self.t_base = int(time.time() * 1000) - (100 * 24 * 3600 * 1000) # 100 days ago

        # 1. Approved low-value transaction ($85.00)
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict, analyst_status)
            VALUES ('TX-SYN-001', 'USR-01', 'Synthetic Tester 1', 'Visa •• 1111', 'Chase', 85.00, 'USD', ?, '192.168.1.1', 'New York, USA', 'DEV-01', 0, 15, 'APPROVED', 'PENDING')
        """, (self.t_base,))

        # 2. Approved high-value transaction ($1250.00)
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict, analyst_status)
            VALUES ('TX-SYN-002', 'USR-02', 'Synthetic Tester 2', 'Mastercard •• 2222', 'Citi', 1250.00, 'USD', ?, '192.168.1.2', 'Chicago, USA', 'DEV-02', 0, 20, 'APPROVED', 'PENDING')
        """, (self.t_base + 3600000,))

        # 3. Challenged transaction ($450.00)
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict, analyst_status)
            VALUES ('TX-SYN-003', 'USR-03', 'Synthetic Tester 3', 'Visa •• 3333', 'Chase', 450.00, 'USD', ?, '192.168.1.3', 'Dallas, USA', 'DEV-03', 1, 65, 'CHALLENGE_3DS', 'PENDING')
        """, (self.t_base + 7200000,))

        # Initialize labels for transactions
        for tx_id in ['TX-SYN-001', 'TX-SYN-002', 'TX-SYN-003']:
            self.conn.execute("""
                INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp)
                VALUES (?, 'UNMATURED', NULL, 'SYSTEM', ?)
            """, (tx_id, self.t_base))

        lifecycle = LabelLifecycleEngine()
        self.matcher = DeterministicTransactionMatcher()
        self.sampling = AuditSamplingController(random_seed=42)
        self.reviewer = ReviewerWorkflowEngine(lifecycle)
        self.reporter = VerifiedDataOperationsReporter()

    def tearDown(self):
        self.conn.close()

    def test_sampling_probabilities_and_ipw(self):
        """Validates 1.0% (< $500) and 3.0% (>= $500) inclusion probabilities and IPWs."""
        # Low value (< $500): p = 0.010, IPW = 100.0
        stratum_low, p_low = self.sampling.determine_stratum_and_prob(85.00, "APPROVED")
        self.assertEqual(stratum_low, "LOW_VALUE_APPROVED")
        self.assertAlmostEqual(p_low, 0.010)
        ipw_low = 1.0 / p_low
        self.assertAlmostEqual(ipw_low, 100.0)

        # High value (>= $500): p = 0.030, IPW = 33.333...
        stratum_high, p_high = self.sampling.determine_stratum_and_prob(1250.00, "APPROVED")
        self.assertEqual(stratum_high, "HIGH_VALUE_APPROVED")
        self.assertAlmostEqual(p_high, 0.030)
        ipw_high = 1.0 / p_high
        self.assertAlmostEqual(ipw_high, 33.333333, places=4)

        # Alerted traffic: p = 1.0, IPW = 1.0
        stratum_alert, p_alert = self.sampling.determine_stratum_and_prob(450.00, "CHALLENGE_3DS")
        self.assertEqual(stratum_alert, "CHALLENGED_ALERT")
        self.assertEqual(p_alert, 1.0)

    def test_csv_dispute_ingestion_and_duplicate_idempotency(self):
        """Verifies CSV batch ingestion, validation, and SHA-256 duplicate batch rejection."""
        ingest_engine = DisputeBatchIngestionEngine(matcher=self.matcher)

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "disputes_batch_01.csv"
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "event_id", "source", "source_event_id", "event_timestamp",
                    "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id"
                ])
                writer.writerow([
                    "DISP-001", "visa_tc40", "TC40-REF-991", str(self.t_base + 100000),
                    "85.00", "USD", "10.4", "CONFIRMED_FRAUD", "TX-SYN-001"
                ])

            # Ingest batch
            summary = ingest_engine.ingest_csv_file(self.conn, str(csv_path))
            self.assertEqual(summary["status"], "SUCCESS")
            self.assertEqual(summary["accepted_events"], 1)
            self.assertEqual(summary["resolved_matches"], 1)

            # Label for TX-SYN-001 should now be CONFIRMED_FRAUD (1) with external provenance
            lbl = self.conn.execute("SELECT current_state, numeric_label, provenance_source, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX-SYN-001'").fetchone()
            self.assertEqual(lbl[0], "CONFIRMED_FRAUD")
            self.assertEqual(lbl[1], 1)
            self.assertEqual(lbl[2], "visa_tc40")
            self.assertEqual(lbl[3], "DISP-001")

            # Duplicate batch ingestion attempt must be skipped idempotently
            dup_summary = ingest_engine.ingest_csv_file(self.conn, str(csv_path))
            self.assertEqual(dup_summary["status"], "DUPLICATE_BATCH_SKIPPED")
            self.assertIn("identical SHA-256 checksum", dup_summary["message"])

    def test_ambiguous_dispute_matching_quarantine(self):
        """Verifies that ambiguous matches are quarantined without altering transaction labels."""
        # Insert two identical amount transactions for the same user within 2 minutes
        t_skew = self.t_base + 500000
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict, analyst_status)
            VALUES ('TX-AMB-A', 'USR-AMB', 'Ambiguous Tester', 'Visa •• 9999', 'Chase', 200.00, 'USD', ?, '192.168.1.10', 'Boston, USA', 'DEV-A', 0, 10, 'APPROVED', 'PENDING')
        """, (t_skew,))
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict, analyst_status)
            VALUES ('TX-AMB-B', 'USR-AMB', 'Ambiguous Tester', 'Visa •• 9999', 'Chase', 200.00, 'USD', ?, '192.168.1.10', 'Boston, USA', 'DEV-B', 0, 10, 'APPROVED', 'PENDING')
        """, (t_skew + 30000,))
        self.conn.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp) VALUES ('TX-AMB-A', 'UNMATURED', NULL, 'SYSTEM', ?)", (t_skew,))
        self.conn.execute("INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp) VALUES ('TX-AMB-B', 'UNMATURED', NULL, 'SYSTEM', ?)", (t_skew,))

        ingest_engine = DisputeBatchIngestionEngine(matcher=self.matcher)
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "ambiguous_disputes.csv"
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "event_id", "source", "source_event_id", "event_timestamp",
                    "dispute_amount", "currency", "reason_code", "outcome_status", "card_masked"
                ])
                # Provide card_masked and amount without exact tx_id -> matches both TX-AMB-A and TX-AMB-B
                writer.writerow([
                    "DISP-AMB-01", "bank_dispute", "DISP-REF-772", str(t_skew + 10000),
                    "200.00", "USD", "FRAUD_CLAIM", "CONFIRMED_FRAUD", "Visa •• 9999"
                ])

            summary = ingest_engine.ingest_csv_file(self.conn, str(csv_path))
            self.assertEqual(summary["ambiguous_matches"], 1)

            # Dispute event must be quarantined as AMBIGUOUS_MATCH
            disp = self.conn.execute("SELECT matching_status, candidate_tx_ids, matched_tx_id FROM dispute_events WHERE event_id = 'DISP-AMB-01'").fetchone()
            self.assertEqual(disp[0], "AMBIGUOUS_MATCH")
            self.assertIn("TX-AMB-A", disp[1])
            self.assertIn("TX-AMB-B", disp[1])
            self.assertIsNone(disp[2])

            # Transaction labels must remain UNMATURED (unmodified)
            lbl_a = self.conn.execute("SELECT current_state FROM transaction_labels WHERE tx_id = 'TX-AMB-A'").fetchone()[0]
            lbl_b = self.conn.execute("SELECT current_state FROM transaction_labels WHERE tx_id = 'TX-AMB-B'").fetchone()[0]
            self.assertEqual(lbl_a, "UNMATURED")
            self.assertEqual(lbl_b, "UNMATURED")

    def test_reviewer_workflow_mandatory_evidence_and_decisions(self):
        """Verifies reviewer decision recording, mandatory evidence enforcement, and audit history."""
        # 1. Evaluate sampling on TX-SYN-002
        # Force selection by setting draw value = 0.001
        self.cur.execute("""
            INSERT INTO audit_sampling_records (
                tx_id, sampling_stratum, configured_probability,
                random_selection_outcome, random_draw_value,
                inverse_probability_weight, selection_timestamp, audit_review_status
            ) VALUES ('TX-SYN-002', 'HIGH_VALUE_APPROVED', 0.030, 1, 0.005, 33.33, ?, 'PENDING')
        """, (self.t_base,))

        pending = self.reviewer.get_pending_audit_samples(self.conn)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["tx_id"], "TX-SYN-002")

        # 2. Conclusive decision without evidence reference must be REJECTED
        with self.assertRaises(ValueError) as ctx:
            self.reviewer.record_audit_review_decision(
                conn=self.conn,
                tx_id="TX-SYN-002",
                reviewer_id="analyst_alice",
                decision="CONFIRMED_LEGITIMATE",
                evidence_reference="", # Empty
            )
        self.assertIn("EVIDENCE_REQUIRED", str(ctx.exception))

        # Generic placeholder evidence must also be REJECTED
        with self.assertRaises(ValueError) as ctx2:
            self.reviewer.record_audit_review_decision(
                conn=self.conn,
                tx_id="TX-SYN-002",
                reviewer_id="analyst_alice",
                decision="CONFIRMED_FRAUD",
                evidence_reference="none", # Placeholder
            )
        self.assertIn("EVIDENCE_INVALID", str(ctx2.exception))

        # 3. Valid decision with independent evidence reference
        res = self.reviewer.record_audit_review_decision(
            conn=self.conn,
            tx_id="TX-SYN-002",
            reviewer_id="analyst_alice",
            decision="CONFIRMED_LEGITIMATE",
            evidence_reference="DOC-AUDIT-2026-88192: Customer phone interview and signed affirmation",
            notes="Cardholder confirmed authorized purchase of home electronics",
        )
        self.assertEqual(res["review_decision"], "CONFIRMED_LEGITIMATE")
        self.assertEqual(res["numeric_label"], 0)
        self.assertEqual(res["provenance_source"], "TWO_SIDED_AUDIT")

        # Verify transaction_labels is updated
        lbl = self.conn.execute("SELECT current_state, numeric_label, provenance_source, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX-SYN-002'").fetchone()
        self.assertEqual(lbl[0], "CONFIRMED_LEGITIMATE")
        self.assertEqual(lbl[1], 0)
        self.assertEqual(lbl[2], "TWO_SIDED_AUDIT")
        self.assertIsNotNone(lbl[3])

        # Verify audit_sampling_records status is COMPLETED
        audit_st = self.conn.execute("SELECT audit_review_status FROM audit_sampling_records WHERE tx_id = 'TX-SYN-002'").fetchone()[0]
        self.assertEqual(audit_st, "COMPLETED")

        # Verify label_lifecycle_history record exists
        hist = self.conn.execute("SELECT previous_state, new_state, actor, provenance_source FROM label_lifecycle_history WHERE tx_id = 'TX-SYN-002' ORDER BY history_id DESC LIMIT 1").fetchone()
        self.assertEqual(hist[0], "UNMATURED")
        self.assertEqual(hist[1], "CONFIRMED_LEGITIMATE")
        self.assertEqual(hist[2], "analyst_alice")
        self.assertEqual(hist[3], "TWO_SIDED_AUDIT")

    def test_dispute_reversal_handling(self):
        """Verifies dispute reversal workflow (merchant representment win)."""
        # Set up a transaction with initial CONFIRMED_FRAUD
        self.cur.execute("""
            INSERT INTO dispute_events (
                event_id, source, source_event_id, matched_tx_id, matching_status,
                dispute_amount, currency, reason_code, event_timestamp, ingestion_timestamp, outcome_status
            ) VALUES ('DISP-REV-01', 'mastercard_safe', 'SAFE-9901', 'TX-SYN-003', 'EXACT_MATCH', 450.00, 'USD', '4837', ?, ?, 'CONFIRMED_FRAUD')
        """, (self.t_base, self.t_base))

        self.conn.execute("""
            UPDATE transaction_labels
            SET current_state = 'CONFIRMED_FRAUD', numeric_label = 1, provenance_source = 'EXTERNAL_DISPUTE_FEED', evidence_event_id = 'DISP-REV-01'
            WHERE tx_id = 'TX-SYN-003'
        """)

        # Execute reversal
        rev_res = self.reviewer.record_dispute_reversal(
            conn=self.conn,
            tx_id="TX-SYN-003",
            dispute_event_id="DISP-REV-01",
            reviewer_id="senior_lead_bob",
            evidence_reference="FEDEX-POD-992100812: Signed physical delivery receipt",
            rationale="Merchant provided FedEx signature proof of delivery matching cardholder billing address",
        )
        self.assertEqual(rev_res["new_state"], "DISPUTE_REVERSED")
        self.assertEqual(rev_res["numeric_label"], 0)
        self.assertEqual(rev_res["provenance_source"], "DISPUTE_REVERSAL")

        # Check transaction_labels
        lbl = self.conn.execute("SELECT current_state, numeric_label, provenance_source FROM transaction_labels WHERE tx_id = 'TX-SYN-003'").fetchone()
        self.assertEqual(lbl[0], "DISPUTE_REVERSED")
        self.assertEqual(lbl[1], 0)
        self.assertEqual(lbl[2], "DISPUTE_REVERSAL")

    def test_operations_reporter_on_synthetic_and_live_db(self):
        """Verifies that the operational reporter audits telemetry and respects admission gates."""
        # Run on synthetic database
        report = self.reporter.generate_operational_audit(self.conn)
        self.assertEqual(report["user_version"], 1)
        self.assertEqual(report["total_transactions"], 3)
        self.assertIn("admission_gates", report)

        md_report = self.reporter.generate_markdown_report(self.conn)
        self.assertIn("# SENTINEL AI — Verified Data Collection Operations Report", md_report)
        self.assertIn("Admission Gate Scorecard", md_report)

        # Run on actual live DB in strictly READ-ONLY mode
        live_db_path = Path("C:/Users/PLAY/.gemini/antigravity/scratch/ai-fraud-detection-java/sentinel_fraud.db")
        if live_db_path.exists():
            live_conn = sqlite3.connect(f"file:{live_db_path.as_posix()}?mode=ro", uri=True)
            live_audit = self.reporter.generate_operational_audit(live_conn)
            live_conn.close()

            # Ensure live DB gates remain strictly BLOCKED
            self.assertEqual(live_audit["admission_gates"]["decision"], "BLOCKED_NO_VERIFIED_LABELS")
            self.assertFalse(live_audit["admission_gates"]["is_eligible"])
            self.assertEqual(live_audit["admission_gates"]["metrics"]["verified_fraud_count"], 0)
            self.assertEqual(live_audit["admission_gates"]["metrics"]["minimum_verified_frauds_target"], 250)


if __name__ == "__main__":
    unittest.main()
