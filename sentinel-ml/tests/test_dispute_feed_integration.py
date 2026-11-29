"""
SENTINEL AI ML — Dispute Feed Integration Readiness & Operational Validation Tests (Phase 15)
Validates the end-to-end provider-neutral dispute ingestion pipeline, deterministic matching,
out-of-order dispute handling, 5-stage evidence governance, representment reversals, dry-run mode,
and admission gate integrity using strictly isolated synthetic fixtures.

SAFEGUARD:
- Synthetic fixtures must NEVER enter the live database (sentinel_fraud.db).
- All tests run on disposable temporary SQLite databases.
"""

import csv
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from src.ingestion.migration import apply_migrations, SCHEMA_V1_DDL
from src.ingestion.matching import DeterministicTransactionMatcher
from src.ingestion.label_lifecycle import LabelLifecycleEngine
from src.ingestion.csv_ingestion import DisputeBatchIngestionEngine
from src.ingestion.admission_gates import NativeDatasetAdmissionGates
from src.ingestion.reviewer_workflow import ReviewerWorkflowEngine
from src.ingestion.evidence_governance import EvidenceGovernanceEngine, GovernanceStage


class TestDisputeFeedIntegration(unittest.TestCase):
    """
    Comprehensive Phase 15 End-to-End Validation Test Suite.
    """

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_dispute_feed_isolated.db"
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.cur = self.conn.cursor()

        # Initialize base tables and apply Schema V1 migrations
        self.cur.execute("""
            CREATE TABLE transactions (
                tx_id TEXT PRIMARY KEY,
                user_id TEXT,
                user_name TEXT,
                card_masked TEXT,
                bank TEXT,
                amount REAL,
                currency TEXT,
                tx_timestamp INTEGER,
                ip_address TEXT,
                location TEXT,
                device_hash TEXT,
                is_vpn_tor INTEGER,
                risk_score INTEGER DEFAULT 0,
                verdict TEXT DEFAULT 'APPROVED',
                analyst_status TEXT DEFAULT 'PENDING'
            );
        """)
        self.conn.executescript(SCHEMA_V1_DDL)

        # Baseline timestamp (e.g. 2026-01-01 00:00:00 UTC)
        self.t_base = 1767225600000

        # Seed synthetic transactions
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict)
            VALUES ('TX-SYN-101', 'USR-01', 'Synthetic Alice', 'Visa •• 1111', 'Chase', 125.50, 'USD', ?, '192.168.1.1', 'New York, USA', 'DEV-1', 0, 15, 'APPROVED')
        """, (self.t_base,))
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict)
            VALUES ('TX-SYN-102', 'USR-02', 'Synthetic Bob', 'Mastercard •• 2222', 'Citi', 340.00, 'USD', ?, '192.168.1.2', 'Chicago, USA', 'DEV-2', 0, 20, 'APPROVED')
        """, (self.t_base + 10000,))
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict)
            VALUES ('TX-SYN-103', 'USR-03', 'Synthetic Charlie', 'Visa •• 3333', 'Chase', 50.00, 'USD', ?, '192.168.1.3', 'Austin, USA', 'DEV-3', 0, 10, 'APPROVED')
        """, (self.t_base + 20000,))

        # Initialize labels as UNMATURED
        for tx in ('TX-SYN-101', 'TX-SYN-102', 'TX-SYN-103'):
            self.conn.execute("""
                INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp)
                VALUES (?, 'UNMATURED', NULL, 'LEGACY_APP_TELEMETRY', ?)
            """, (tx, self.t_base))
        self.conn.commit()

        self.matcher = DeterministicTransactionMatcher()
        self.lifecycle = LabelLifecycleEngine()
        self.ingest_engine = DisputeBatchIngestionEngine(matcher=self.matcher, lifecycle=self.lifecycle)
        self.governance = EvidenceGovernanceEngine()

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_provider_neutral_batch_ingestion_valid(self):
        """1. Valid dispute batches in provider-neutral CSV format."""
        csv_path = Path(self.temp_dir.name) / "valid_feed.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "event_id", "source", "source_event_id", "event_timestamp",
                "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id"
            ])
            writer.writerow([
                "DISP-FEED-001", "external_dispute_feed", "EXT-REF-101", str(self.t_base + 50000),
                "125.50", "USD", "10.4_FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"
            ])

        summary = self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))
        self.assertEqual(summary["status"], "SUCCESS")
        self.assertEqual(summary["total_rows"], 1)
        self.assertEqual(summary["accepted_events"], 1)
        self.assertEqual(summary["resolved_matches"], 1)
        self.assertEqual(summary["rejected_rows"], 0)

        # Verify transaction label transitioned to CONFIRMED_FRAUD with numeric_label = 1
        lbl = self.conn.execute(
            "SELECT current_state, numeric_label, provenance_source, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX-SYN-101'"
        ).fetchone()
        self.assertEqual(lbl[0], "CONFIRMED_FRAUD")
        self.assertEqual(lbl[1], 1)
        self.assertEqual(lbl[2], "external_dispute_feed")
        self.assertEqual(lbl[3], "DISP-FEED-001")

        # Verify batch record logged
        batch_rec = self.conn.execute("SELECT status, accepted_events FROM batch_ingestion_records WHERE batch_id = ?", (summary["batch_id"],)).fetchone()
        self.assertEqual(batch_rec[0], "SUCCESS")
        self.assertEqual(batch_rec[1], 1)

    def test_missing_required_headers_rejection(self):
        """2. CSV missing required headers is rejected before database writes."""
        csv_path = Path(self.temp_dir.name) / "missing_headers.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            # Missing reason_code and event_timestamp
            writer.writerow(["event_id", "source", "source_event_id", "dispute_amount", "currency", "outcome_status"])
            writer.writerow(["DISP-FAIL-01", "external_feed", "REF-01", "100.00", "USD", "CONFIRMED_FRAUD"])

        with self.assertRaises(ValueError) as ctx:
            self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))
        self.assertIn("Missing required columns", str(ctx.exception))

        # Database must remain untouched
        batch_count = self.conn.execute("SELECT COUNT(*) FROM batch_ingestion_records").fetchone()[0]
        self.assertEqual(batch_count, 0)

    def test_row_level_validation_malformed_values(self):
        """3. Invalid timestamps, amounts, currencies, and outcome enums rejected at row level."""
        csv_path = Path(self.temp_dir.name) / "malformed_rows.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "event_id", "source", "source_event_id", "event_timestamp",
                "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id"
            ])
            # Row 1: Negative amount
            writer.writerow(["DISP-ERR-01", "external_feed", "REF-01", str(self.t_base), "-25.00", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])
            # Row 2: Non-positive timestamp
            writer.writerow(["DISP-ERR-02", "external_feed", "REF-02", "0", "50.00", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])
            # Row 3: Invalid currency
            writer.writerow(["DISP-ERR-03", "external_feed", "REF-03", str(self.t_base), "50.00", "INVALID", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])
            # Row 4: Invalid outcome enum
            writer.writerow(["DISP-ERR-04", "external_feed", "REF-04", str(self.t_base), "50.00", "USD", "FRAUD", "NOT_A_STATUS", "TX-SYN-101"])
            # Row 5: Valid row
            writer.writerow(["DISP-VALID-05", "external_feed", "REF-05", str(self.t_base), "125.50", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])

        summary = self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))
        self.assertEqual(summary["status"], "PARTIAL_SUCCESS")
        self.assertEqual(summary["total_rows"], 5)
        self.assertEqual(summary["rejected_rows"], 4)
        self.assertEqual(summary["accepted_events"], 1)
        self.assertEqual(len(summary["row_errors"]), 4)

    def test_duplicate_batch_and_duplicate_events(self):
        """4. Idempotent deduplication of identical batches and duplicate dispute events."""
        csv_path = Path(self.temp_dir.name) / "dedup_batch.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "event_id", "source", "source_event_id", "event_timestamp",
                "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id"
            ])
            writer.writerow(["DISP-DEDUP-01", "external_feed", "REF-DUP-1", str(self.t_base), "125.50", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])
            # Intra-batch duplicate of same source + source_event_id
            writer.writerow(["DISP-DEDUP-02", "external_feed", "REF-DUP-1", str(self.t_base), "125.50", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])

        # First ingestion: accepts 1, rejects intra-batch duplicate
        res1 = self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))
        self.assertEqual(res1["accepted_events"], 1)
        self.assertEqual(res1["duplicate_events"], 1)

        # Second ingestion: whole batch detected as duplicate via SHA-256
        res2 = self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))
        self.assertEqual(res2["status"], "DUPLICATE_BATCH_SKIPPED")

    def test_deterministic_matching_tiers_and_quarantine(self):
        """5. Exact, composite, unmatched, and ambiguous matching quarantine."""
        # Add a 4th transaction identical in amount and card to TX-SYN-103 to test ambiguity
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict)
            VALUES ('TX-SYN-103B', 'USR-03', 'Synthetic Charlie 2', 'Visa •• 3333', 'Chase', 50.00, 'USD', ?, '192.168.1.3', 'Austin, USA', 'DEV-3', 0, 10, 'APPROVED')
        """, (self.t_base + 25000,))
        self.conn.commit()

        csv_path = Path(self.temp_dir.name) / "matching_tiers.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "event_id", "source", "source_event_id", "event_timestamp",
                "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id", "card_masked"
            ])
            # Tier 1: Exact direct tx_id match
            writer.writerow(["DISP-EXACT", "external_feed", "REF-EXACT", str(self.t_base), "125.50", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101", ""])
            # Tier 2: Composite match on card + amount + time
            writer.writerow(["DISP-COMPOSITE", "external_feed", "REF-COMP", str(self.t_base + 12000), "340.00", "USD", "FRAUD", "CONFIRMED_FRAUD", "", "Mastercard •• 2222"])
            # Ambiguous: matches both TX-SYN-103 and TX-SYN-103B
            writer.writerow(["DISP-AMBIGUOUS", "external_feed", "REF-AMB", str(self.t_base + 22000), "50.00", "USD", "FRAUD", "CONFIRMED_FRAUD", "", "Visa •• 3333"])
            # Unmatched: no transaction in DB
            writer.writerow(["DISP-UNMATCHED", "external_feed", "REF-UNM", str(self.t_base), "9999.00", "USD", "FRAUD", "CONFIRMED_FRAUD", "", "Discover •• 0000"])

        summary = self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))
        self.assertEqual(summary["resolved_matches"], 2)  # exact + composite
        self.assertEqual(summary["ambiguous_matches"], 1)
        self.assertEqual(summary["unmatched_events"], 1)

        # Verify ambiguous record quarantined
        amb_row = self.conn.execute("SELECT matching_status, candidate_tx_ids, matched_tx_id FROM dispute_events WHERE event_id = 'DISP-AMBIGUOUS'").fetchone()
        self.assertEqual(amb_row[0], "AMBIGUOUS_MATCH")
        self.assertIn("TX-SYN-103", amb_row[1])
        self.assertIn("TX-SYN-103B", amb_row[1])
        self.assertIsNone(amb_row[2])

        # Verify unmatched record quarantined
        unm_row = self.conn.execute("SELECT matching_status, matched_tx_id FROM dispute_events WHERE event_id = 'DISP-UNMATCHED'").fetchone()
        self.assertEqual(unm_row[0], "UNMATCHED")
        self.assertIsNone(unm_row[1])

    def test_out_of_order_dispute_events_protection(self):
        """6. Out-of-order interim dispute does not regress an established conclusive outcome."""
        # Transaction TX-SYN-101 receives conclusive CONFIRMED_FRAUD at T=2000
        t_conclusive = self.t_base + 2000000
        evt_conclusive = {
            "event_id": "DISP-LATE-01",
            "source": "external_dispute_feed",
            "source_event_id": "REF-LATE-1",
            "matched_tx_id": "TX-SYN-101",
            "matching_status": "EXACT_MATCH",
            "dispute_amount": 125.50,
            "currency": "USD",
            "reason_code": "10.4",
            "event_timestamp": t_conclusive,
            "ingestion_timestamp": t_conclusive,
            "outcome_status": "CONFIRMED_FRAUD",
            "batch_id": "BATCH-01",
        }
        self.lifecycle.reconcile_dispute_event(self.conn, "TX-SYN-101", evt_conclusive)

        lbl_before = self.conn.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX-SYN-101'").fetchone()
        self.assertEqual(lbl_before[0], "CONFIRMED_FRAUD")
        self.assertEqual(lbl_before[1], 1)

        # Later, an out-of-order interim dispute notice arrives with timestamp T=1000 (earlier than conclusive event)
        t_stale = self.t_base + 1000000
        evt_stale_interim = {
            "event_id": "DISP-STALE-INTERIM",
            "source": "external_dispute_feed",
            "source_event_id": "REF-STALE-1",
            "matched_tx_id": "TX-SYN-101",
            "matching_status": "EXACT_MATCH",
            "dispute_amount": 125.50,
            "currency": "USD",
            "reason_code": "INQUIRY",
            "event_timestamp": t_stale,
            "ingestion_timestamp": t_conclusive + 50000,
            "outcome_status": "DISPUTED_PENDING",
            "batch_id": "BATCH-02",
        }
        self.lifecycle.reconcile_dispute_event(self.conn, "TX-SYN-101", evt_stale_interim)

        # Verify state did NOT regress to DISPUTED_PENDING
        lbl_after = self.conn.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX-SYN-101'").fetchone()
        self.assertEqual(lbl_after[0], "CONFIRMED_FRAUD")
        self.assertEqual(lbl_after[1], 1)

        # Verify out-of-order audit record logged in history
        hist = self.conn.execute(
            "SELECT new_state, transition_reason FROM label_lifecycle_history WHERE tx_id = 'TX-SYN-101' ORDER BY history_id DESC LIMIT 1"
        ).fetchone()
        self.assertIn("Out-of-order interim dispute received", hist[1])

    def test_representment_outcomes_and_governance(self):
        """7. Representment outcomes & verification rule: reversals do not automatically create verified-legit labels."""
        # 1. Transaction receives dispute
        t_disp = self.t_base + 100000
        evt_disp = {
            "event_id": "DISP-REV-1",
            "source": "external_dispute_feed",
            "source_event_id": "REF-R1",
            "matched_tx_id": "TX-SYN-102",
            "matching_status": "EXACT_MATCH",
            "dispute_amount": 340.00,
            "currency": "USD",
            "reason_code": "FRAUD_CLAIM",
            "event_timestamp": t_disp,
            "ingestion_timestamp": t_disp,
            "outcome_status": "CONFIRMED_FRAUD",
            "batch_id": "B-01",
        }
        self.lifecycle.reconcile_dispute_event(self.conn, "TX-SYN-102", evt_disp)

        # 2. Merchant wins representment -> DISPUTE_REVERSED
        reviewer = ReviewerWorkflowEngine(lifecycle_engine=self.lifecycle)
        rev_res = reviewer.record_dispute_reversal(
            conn=self.conn,
            tx_id="TX-SYN-102",
            dispute_event_id="DISP-REV-1",
            reviewer_id="REV-CHENG",
            evidence_reference="REPRESENTMENT-WIN-DOC-7721",
            rationale="Merchant won chargeback representment via signed courier delivery receipt",
            timestamp_ms=t_disp + 50000,
        )
        self.assertEqual(rev_res["new_state"], "DISPUTE_REVERSED")

        # 3. Governance check: uncorroborated representment win FAILS Stage 4 as verified-legitimate
        lbl = self.conn.execute("SELECT tx_id, current_state, numeric_label, provenance_source, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX-SYN-102'").fetchone()
        gov_eval = self.governance.evaluate_label_governance(dict(lbl))
        self.assertIn(GovernanceStage.STAGE_1_EVIDENCE_RECEIVED.value, gov_eval["passed_stages"])
        self.assertIn(GovernanceStage.STAGE_2_SOURCE_AUTHENTICATED.value, gov_eval["passed_stages"])
        self.assertIn(GovernanceStage.STAGE_3_EVIDENCE_REVIEWED.value, gov_eval["passed_stages"])
        self.assertNotIn(GovernanceStage.STAGE_4_OUTCOME_VERIFIED.value, gov_eval["passed_stages"])
        self.assertFalse(gov_eval["is_training_eligible"])
        self.assertIn("does not automatically verify non-fraud", gov_eval["failure_reasons"][0])

        # 4. Admission gates: uncorroborated representment win is NOT counted in verified_legit_count
        gates = NativeDatasetAdmissionGates()
        gate_res = gates.evaluate_database(self.conn)
        self.assertEqual(gate_res["metrics"]["verified_legit_count"], 0)
        self.assertEqual(gate_res["metrics"]["unverified_reversal_count"], 1)

    def test_dry_run_mode_zero_database_mutations(self):
        """8. Dry-run ingestion reports proposed changes without committing mutations."""
        csv_path = Path(self.temp_dir.name) / "dry_run_batch.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "event_id", "source", "source_event_id", "event_timestamp",
                "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id"
            ])
            writer.writerow(["DISP-DRY-01", "external_feed", "REF-DRY-1", str(self.t_base), "125.50", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])

        # Execute dry-run
        summary = self.ingest_engine.ingest_csv_file(self.conn, str(csv_path), dry_run=True)
        self.assertTrue(summary["is_dry_run"])
        self.assertEqual(summary["status"], "DRY_RUN_SUCCESS")
        self.assertEqual(summary["proposed_inserts_dispute_events"], 1)
        self.assertEqual(summary["proposed_label_updates"], 1)

        # Database must have zero mutations
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM batch_ingestion_records").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM dispute_events").fetchone()[0], 0)
        lbl = self.conn.execute("SELECT current_state FROM transaction_labels WHERE tx_id = 'TX-SYN-101'").fetchone()
        self.assertEqual(lbl[0], "UNMATURED")

    def test_partial_failure_rollback_and_recovery(self):
        """9. Write transaction failures roll back cleanly leaving recoverable state."""
        csv_path = Path(self.temp_dir.name) / "partial_fail.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "event_id", "source", "source_event_id", "event_timestamp",
                "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id"
            ])
            writer.writerow(["DISP-FAIL-01", "external_feed", "REF-F1", str(self.t_base), "125.50", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])

        # Force a database error during write transaction by installing an abort trigger
        self.cur.execute("""
            CREATE TRIGGER fail_dispute_insert BEFORE INSERT ON dispute_events
            BEGIN
                SELECT RAISE(FAIL, 'Simulated write failure during dispute event persistence');
            END;
        """)
        with self.assertRaises(RuntimeError) as ctx:
            self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))
        self.assertIn("Database write transaction failed", str(ctx.exception))

        # Drop trigger and verify clean recovery
        self.cur.execute("DROP TRIGGER fail_dispute_insert")
        summary = self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))
        self.assertEqual(summary["status"], "SUCCESS")

    def test_label_lifecycle_history_auditability(self):
        """10. Complete chronological lifecycle history audit trail."""
        csv_path = Path(self.temp_dir.name) / "history_audit.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "event_id", "source", "source_event_id", "event_timestamp",
                "dispute_amount", "currency", "reason_code", "outcome_status", "tx_id"
            ])
            writer.writerow(["DISP-HIST-01", "external_feed", "REF-H1", str(self.t_base + 1000), "125.50", "USD", "FRAUD", "CONFIRMED_FRAUD", "TX-SYN-101"])

        self.ingest_engine.ingest_csv_file(self.conn, str(csv_path))

        history = self.conn.execute(
            "SELECT previous_state, new_state, numeric_label, provenance_source, evidence_event_id, actor FROM label_lifecycle_history WHERE tx_id = 'TX-SYN-101'"
        ).fetchall()
        self.assertGreaterEqual(len(history), 1)
        self.assertEqual(history[0][0], "UNMATURED")
        self.assertEqual(history[0][1], "CONFIRMED_FRAUD")
        self.assertEqual(history[0][2], 1)
        self.assertEqual(history[0][3], "external_feed")
        self.assertEqual(history[0][4], "DISP-HIST-01")
        self.assertEqual(history[0][5], "DISPUTE_INGESTION_ENGINE")

    def test_evidence_governance_five_stages(self):
        """11. Direct validation of 5-stage Evidence Governance Engine."""
        # Test generic evidence rejection (Stage 1 failure)
        bad_evidence = {
            "tx_id": "TX-01",
            "current_state": "CONFIRMED_FRAUD",
            "numeric_label": 1,
            "provenance_source": "visa_tc40",
            "evidence_event_id": "none",
        }
        res1 = self.governance.evaluate_label_governance(bad_evidence)
        self.assertEqual(res1["failed_stage"], GovernanceStage.STAGE_1_EVIDENCE_RECEIVED.value)
        self.assertFalse(res1["is_training_eligible"])

        # Test uncorroborated legacy telemetry rejection (Stage 2 failure)
        legacy_fraud = {
            "tx_id": "TX-02",
            "current_state": "CONFIRMED_FRAUD",
            "numeric_label": 1,
            "provenance_source": "LEGACY_APP_TELEMETRY",
            "evidence_event_id": "UI_ALERT_CLICK",
        }
        res2 = self.governance.evaluate_label_governance(legacy_fraud)
        self.assertEqual(res2["failed_stage"], GovernanceStage.STAGE_2_SOURCE_AUTHENTICATED.value)
        self.assertFalse(res2["is_training_eligible"])

        # Test synthetic record barred from training eligibility (Stage 5 failure)
        synthetic_record = {
            "tx_id": "TX-SYN-03",
            "current_state": "CONFIRMED_FRAUD",
            "numeric_label": 1,
            "provenance_source": "visa_tc40",
            "evidence_event_id": "EVT-AUTHENTIC-101",
        }
        d_evt = {"source": "visa_tc40", "matching_status": "EXACT_MATCH", "outcome_status": "CONFIRMED_FRAUD"}
        res3 = self.governance.evaluate_label_governance(synthetic_record, dispute_event=d_evt, is_synthetic=True)
        self.assertIn(GovernanceStage.STAGE_4_OUTCOME_VERIFIED.value, res3["passed_stages"])
        self.assertEqual(res3["failed_stage"], GovernanceStage.STAGE_5_TRAINING_ELIGIBLE.value)
        self.assertFalse(res3["is_training_eligible"])
        self.assertIn("Synthetic test fixture data cannot enter real training sets", res3["failure_reasons"][0])


if __name__ == "__main__":
    unittest.main()
