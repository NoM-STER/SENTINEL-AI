"""
SENTINEL AI ML — Phase 16: Audit Sampling & Evidence Collection Validation Tests
Validates the approved-transaction stratified Bernoulli sampling policy,
idempotent de-duplication, input validation, reviewer queue transitions,
evidence reference governance, unresolved dispute quarantining, and admission-gate calculations.

SAFEGUARD:
- Synthetic fixtures must NEVER enter the live database (sentinel_fraud.db).
- All tests run on disposable temporary SQLite databases with explicitly synthetic records.
"""

import math
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from src.ingestion.migration import SCHEMA_V1_DDL
from src.ingestion.audit_sampling import AuditSamplingController
from src.ingestion.reviewer_workflow import ReviewerWorkflowEngine
from src.ingestion.label_lifecycle import LabelLifecycleEngine
from src.ingestion.evidence_governance import EvidenceGovernanceEngine, GovernanceStage
from src.ingestion.admission_gates import NativeDatasetAdmissionGates


class TestAuditSamplingAndEvidenceCollection(unittest.TestCase):
    """
    Focused Phase 16 Validation Test Suite for Sampling, Review Queues, and Governance.
    """

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_sampling_isolated.db"
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.cur = self.conn.cursor()

        # Create schema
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

        self.t_base = 1767225600000

        # Seed synthetic transactions
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict)
            VALUES ('TX-SYN-001', 'USR-01', 'Synthetic Alice', 'Visa •• 1111', 'Chase', 120.00, 'USD', ?, '192.168.1.1', 'New York, USA', 'DEV-1', 0, 10, 'APPROVED')
        """, (self.t_base,))
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict)
            VALUES ('TX-SYN-002', 'USR-02', 'Synthetic Bob', 'Mastercard •• 2222', 'Citi', 850.00, 'USD', ?, '192.168.1.2', 'Chicago, USA', 'DEV-2', 0, 15, 'APPROVED')
        """, (self.t_base + 1000,))
        self.cur.execute("""
            INSERT INTO transactions (tx_id, user_id, user_name, card_masked, bank, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, risk_score, verdict)
            VALUES ('TX-SYN-003', 'USR-03', 'Synthetic Charlie', 'Visa •• 3333', 'Chase', 450.00, 'USD', ?, '192.168.1.3', 'Austin, USA', 'DEV-3', 0, 10, 'APPROVED')
        """, (self.t_base + 2000,))

        # Initialize labels as UNMATURED
        for tx in ('TX-SYN-001', 'TX-SYN-002', 'TX-SYN-003'):
            self.conn.execute("""
                INSERT INTO transaction_labels (tx_id, current_state, numeric_label, provenance_source, last_updated_timestamp)
                VALUES (?, 'UNMATURED', NULL, 'LEGACY_APP_TELEMETRY', ?)
            """, (tx, self.t_base))
        self.conn.commit()

        self.sampler = AuditSamplingController(
            base_probability=0.010,
            high_value_threshold=500.0,
            high_value_probability=0.030,
            random_seed=42,
        )
        self.lifecycle = LabelLifecycleEngine()
        self.reviewer = ReviewerWorkflowEngine(lifecycle_engine=self.lifecycle)
        self.governance = EvidenceGovernanceEngine()

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_sampling_strata_inclusion_probabilities_and_ipw(self):
        """1. Validates stratified Bernoulli sampling parameters: <500 (1%, IPW=100) vs >=500 (3%, IPW=33.33)."""
        # Low-value approved transaction ($120.00 < $500.00)
        res_low = self.sampler.sample_transaction(self.conn, "TX-SYN-001", amount=120.00, verdict="APPROVED")
        self.assertEqual(res_low["sampling_stratum"], "LOW_VALUE_APPROVED")
        self.assertAlmostEqual(res_low["configured_probability"], 0.010)
        self.assertAlmostEqual(res_low["inverse_probability_weight"], 100.0)

        # High-value approved transaction ($850.00 >= $500.00)
        res_high = self.sampler.sample_transaction(self.conn, "TX-SYN-002", amount=850.00, verdict="APPROVED")
        self.assertEqual(res_high["sampling_stratum"], "HIGH_VALUE_APPROVED")
        self.assertAlmostEqual(res_high["configured_probability"], 0.030)
        self.assertAlmostEqual(res_high["inverse_probability_weight"], 1.0 / 0.030, places=4)

        # Verify audit review status logic: selected transactions are PENDING, unselected are EXEMPT
        st_low = self.conn.execute("SELECT audit_review_status, random_selection_outcome FROM audit_sampling_records WHERE tx_id = 'TX-SYN-001'").fetchone()
        expected_status_low = "PENDING" if st_low[1] == 1 else "EXEMPT"
        self.assertEqual(st_low[0], expected_status_low)

    def test_sampling_statistical_distribution_bernoulli(self):
        """2. Validates statistical compliance of Bernoulli draws over a synthetic population of 10,000 trials."""
        n_trials = 10000
        p_target = 0.030
        sampler = AuditSamplingController(high_value_probability=p_target, random_seed=999)

        selections = 0
        for _ in range(n_trials):
            draw = sampler.rng.random()
            if draw < p_target:
                selections += 1

        empirical_p = selections / n_trials
        # Standard error under binomial: sqrt(p * (1-p) / n)
        std_err = math.sqrt(p_target * (1.0 - p_target) / n_trials)
        z_score = abs(empirical_p - p_target) / std_err

        # Verify empirical frequency is within 3 standard errors (99.7% confidence interval)
        self.assertLess(z_score, 3.0, f"Empirical frequency {empirical_p:.4f} deviated from target {p_target} (z={z_score:.2f})")

    def test_idempotent_duplicate_sampling_prevention(self):
        """3. Validates that duplicate sampling requests return existing records without re-sampling."""
        # Initial evaluation
        res1 = self.sampler.sample_transaction(self.conn, "TX-SYN-001", amount=120.00, verdict="APPROVED")
        self.assertTrue(res1["is_newly_evaluated"])
        outcome1 = res1["random_selection_outcome"]
        draw1 = res1["random_draw_value"]

        # Duplicate evaluation of identical tx_id
        res2 = self.sampler.sample_transaction(self.conn, "TX-SYN-001", amount=120.00, verdict="APPROVED")
        self.assertFalse(res2["is_newly_evaluated"])
        self.assertEqual(res2["random_selection_outcome"], outcome1)
        self.assertEqual(res2["random_draw_value"], draw1)

        # Database must still have exactly 1 record
        count = self.conn.execute("SELECT COUNT(*) FROM audit_sampling_records WHERE tx_id = 'TX-SYN-001'").fetchone()[0]
        self.assertEqual(count, 1)

    def test_ineligible_transaction_handling(self):
        """4. Rejects invalid transaction identifiers and negative amounts."""
        # Empty tx_id
        with self.assertRaises(ValueError) as ctx1:
            self.sampler.sample_transaction(self.conn, "", amount=100.00)
        self.assertIn("INELIGIBLE_TRANSACTION", str(ctx1.exception))

        # Whitespace tx_id
        with self.assertRaises(ValueError) as ctx2:
            self.sampler.sample_transaction(self.conn, "   ", amount=100.00)
        self.assertIn("INELIGIBLE_TRANSACTION", str(ctx2.exception))

        # Negative amount
        with self.assertRaises(ValueError) as ctx3:
            self.sampler.sample_transaction(self.conn, "TX-NEG", amount=-50.00)
        self.assertIn("INELIGIBLE_TRANSACTION", str(ctx3.exception))

    def test_review_queue_filtering(self):
        """5. Verifies review queue contains only sampled transactions with PENDING status."""
        # Force one transaction as selected (draw < p)
        self.cur.execute("""
            INSERT INTO audit_sampling_records (
                tx_id, sampling_stratum, configured_probability,
                random_selection_outcome, random_draw_value,
                inverse_probability_weight, selection_timestamp, audit_review_status
            ) VALUES ('TX-SYN-002', 'HIGH_VALUE_APPROVED', 0.030, 1, 0.010, 33.33, ?, 'PENDING')
        """, (self.t_base,))

        # Force another transaction as unselected (outcome = 0, status = EXEMPT)
        self.cur.execute("""
            INSERT INTO audit_sampling_records (
                tx_id, sampling_stratum, configured_probability,
                random_selection_outcome, random_draw_value,
                inverse_probability_weight, selection_timestamp, audit_review_status
            ) VALUES ('TX-SYN-003', 'LOW_VALUE_APPROVED', 0.010, 0, 0.500, 100.0, ?, 'EXEMPT')
        """, (self.t_base,))
        self.conn.commit()

        # Query pending queue
        queue = self.reviewer.get_pending_audit_samples(self.conn)
        self.assertEqual(len(queue), 1)
        self.assertEqual(queue[0]["tx_id"], "TX-SYN-002")
        self.assertEqual(queue[0]["audit_review_status"], "PENDING")

    def test_mandatory_evidence_governance_in_review(self):
        """6. Rejects generic placeholder evidence and accepts traceable documentary evidence."""
        # Insert pending audit record for TX-SYN-002
        self.cur.execute("""
            INSERT INTO audit_sampling_records (
                tx_id, sampling_stratum, configured_probability,
                random_selection_outcome, random_draw_value,
                inverse_probability_weight, selection_timestamp, audit_review_status
            ) VALUES ('TX-SYN-002', 'HIGH_VALUE_APPROVED', 0.030, 1, 0.010, 33.33, ?, 'PENDING')
        """, (self.t_base,))
        self.conn.commit()

        # Generic evidence placeholder must be rejected
        for bad_ref in ("", "none", "n/a", "unknown", "test", "pending", "null"):
            with self.assertRaises(ValueError) as ctx:
                self.reviewer.record_audit_review_decision(
                    conn=self.conn,
                    tx_id="TX-SYN-002",
                    reviewer_id="REV-OPS-01",
                    decision="CONFIRMED_LEGITIMATE",
                    evidence_reference=bad_ref,
                )
            self.assertIn("EVIDENCE_", str(ctx.exception))

        # Traceable documentary evidence accepted
        valid_res = self.reviewer.record_audit_review_decision(
            conn=self.conn,
            tx_id="TX-SYN-002",
            reviewer_id="REV-OPS-01",
            decision="CONFIRMED_LEGITIMATE",
            evidence_reference="DOC-AFFIDAVIT-SIGNED-8821",
            notes="Customer telephone verification and photo ID corroborated delivery",
        )
        self.assertEqual(valid_res["review_decision"], "CONFIRMED_LEGITIMATE")
        self.assertEqual(valid_res["numeric_label"], 0)
        self.assertEqual(valid_res["audit_review_status"], "COMPLETED")

        # Verify transaction label updated
        lbl = self.conn.execute("SELECT current_state, numeric_label, provenance_source FROM transaction_labels WHERE tx_id = 'TX-SYN-002'").fetchone()
        self.assertEqual(lbl[0], "CONFIRMED_LEGITIMATE")
        self.assertEqual(lbl[1], 0)
        self.assertEqual(lbl[2], "TWO_SIDED_AUDIT")

    def test_unresolved_insufficient_evidence_handling(self):
        """7. Unresolved cases remain unresolved (numeric_label=NULL) and barred from training."""
        self.cur.execute("""
            INSERT INTO audit_sampling_records (
                tx_id, sampling_stratum, configured_probability,
                random_selection_outcome, random_draw_value,
                inverse_probability_weight, selection_timestamp, audit_review_status
            ) VALUES ('TX-SYN-002', 'HIGH_VALUE_APPROVED', 0.030, 1, 0.010, 33.33, ?, 'PENDING')
        """, (self.t_base,))
        self.conn.commit()

        res = self.reviewer.record_audit_review_decision(
            conn=self.conn,
            tx_id="TX-SYN-002",
            reviewer_id="REV-OPS-01",
            decision="UNRESOLVED_INSUFFICIENT_EVIDENCE",
            evidence_reference="INCONCLUSIVE_ATTEMPTS_EXHAUSTED",
            notes="Cardholder did not respond to 3 contact challenges; no chargeback received",
        )
        self.assertEqual(res["review_decision"], "UNRESOLVED_INSUFFICIENT_EVIDENCE")
        self.assertIsNone(res["numeric_label"])
        self.assertEqual(res["audit_review_status"], "UNRESOLVED")

        # Verify transaction label state
        lbl = self.conn.execute("SELECT current_state, numeric_label FROM transaction_labels WHERE tx_id = 'TX-SYN-002'").fetchone()
        self.assertEqual(lbl[0], "UNRESOLVED_INSUFFICIENT_EVIDENCE")
        self.assertIsNone(lbl[1])

        # Verify barred from training eligibility in Governance Engine
        lbl_full = self.conn.execute(
            "SELECT tx_id, current_state, numeric_label, provenance_source, evidence_event_id FROM transaction_labels WHERE tx_id = 'TX-SYN-002'"
        ).fetchone()
        gov = self.governance.evaluate_label_governance(dict(lbl_full))
        self.assertFalse(gov["is_training_eligible"])
        self.assertEqual(gov["failed_stage"], GovernanceStage.STAGE_2_SOURCE_AUTHENTICATED.value)
        self.assertIn("unresolved_audit", gov["failure_reasons"][0])

    def test_batch_unsampled_processing_and_transaction_commit(self):
        """8. Validates batch unsampled approved transaction evaluation and persistence."""
        summary = self.sampler.process_unsampled_approved_batch(self.conn, limit=100)
        self.assertEqual(summary["evaluated_count"], 3)
        self.assertGreaterEqual(summary["selected_for_audit_count"], 0)

        # Verify all 3 transactions have sampling records committed
        count = self.conn.execute("SELECT COUNT(*) FROM audit_sampling_records").fetchone()[0]
        self.assertEqual(count, 3)

        # Second batch pass should find 0 unsampled transactions
        summary2 = self.sampler.process_unsampled_approved_batch(self.conn, limit=100)
        self.assertEqual(summary2["evaluated_count"], 0)


if __name__ == "__main__":
    unittest.main()
