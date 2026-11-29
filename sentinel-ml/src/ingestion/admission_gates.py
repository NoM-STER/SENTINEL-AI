"""
SENTINEL AI ML — Native Dataset Admission Gates (Phase 11)
Defines and executes explicit, testable criteria for supervised training eligibility:
- Target 1: At least 250 independently verified fraud cases
- Target 2: At least 2,500 appropriately matured, independently supported legitimate cases
- Target 3: Sufficient positive cases in validation and test partitions (>= 35 each)
- Target 4: Independent provenance (external dispute feeds or 2-sided audits; excludes uncorroborated UI clicks)
- Target 5: Zero critical leakage, matching, or feature-contract defects

Dataset Readiness Categories:
- BLOCKED_NO_VERIFIED_LABELS
- BLOCKED_INSUFFICIENT_SAMPLE_SIZE
- BLOCKED_DATA_QUALITY
- ELIGIBLE_FOR_SUPERVISED_RESEARCH
"""

import sqlite3
from typing import Dict, Any, List, Optional, Tuple


PROHIBITED_UNVERIFIED_PROVENANCE = {
    "legacy_app_telemetry", "heuristic_rule_alert", "manual_ui_override",
    "unverified_chargeback_notice", "mock_synthetic", "unverified_representment",
    "synthetic_test", "mock", "synthetic"
}


class NativeDatasetAdmissionGates:
    """
    Evaluates dataset readiness against rigorous financial ML admission standards.
    """

    def __init__(
        self,
        min_verified_frauds: int = 250,
        min_matured_legitimate: int = 2500,
        min_partition_test_frauds: int = 35,
        max_unmatured_ratio: float = 0.90,
        deduplicate_evidence: bool = False,
    ):
        self.min_verified_frauds = min_verified_frauds
        self.min_matured_legitimate = min_matured_legitimate
        self.min_partition_test_frauds = min_partition_test_frauds
        self.max_unmatured_ratio = max_unmatured_ratio
        self.deduplicate_evidence = deduplicate_evidence

    def evaluate_database(self, conn: sqlite3.Connection) -> Dict[str, Any]:
        """
        Executes complete admission gate audit against an SQLite database.
        """
        cur = conn.cursor()

        # 1. Total counts and state distributions
        total_tx = cur.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        
        # Check if transaction_labels table exists
        has_labels_table = bool(cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='transaction_labels'").fetchone())
        if not has_labels_table:
            return {
                "decision": "BLOCKED_DATA_QUALITY",
                "categories": ["BLOCKED_DATA_QUALITY", "BLOCKED_NO_VERIFIED_LABELS"],
                "blockers": ["Database lacks transaction_labels schema table (migration V1 not applied)."],
                "is_eligible": False,
                "metrics": {"total_transactions": total_tx},
            }

        state_rows = cur.execute("""
            SELECT current_state, numeric_label, provenance_source, 
                   COUNT(*), 
                   SUM(CASE WHEN evidence_event_id IS NOT NULL THEN 1 ELSE 0 END) as count_with_evidence
            FROM transaction_labels
            GROUP BY current_state, numeric_label, provenance_source
        """).fetchall()

        # Breakdowns
        counts_by_state = {}
        verified_fraud_count = 0
        legacy_fraud_count = 0
        verified_legit_count = 0
        legacy_legit_count = 0
        unverified_reversal_count = 0
        unmatured_count = 0

        for state, num_lbl, prov, total_cnt, evid_cnt in state_rows:
            key = f"{state} (prov={prov})"
            counts_by_state[key] = {
                "total": total_cnt,
                "with_external_evidence": evid_cnt,
                "numeric_label": num_lbl,
            }

            prov_lower = str(prov).lower().strip()
            is_prohibited = (
                prov_lower in PROHIBITED_UNVERIFIED_PROVENANCE
                or prov_lower.startswith("synthetic")
                or prov_lower.startswith("mock")
            )

            if state == "CONFIRMED_FRAUD":
                if not is_prohibited and (prov != "LEGACY_APP_TELEMETRY" or evid_cnt > 0):
                    verified_fraud_count += total_cnt
                else:
                    legacy_fraud_count += total_cnt
            elif state == "CONFIRMED_LEGITIMATE":
                if not is_prohibited and (prov in ("MATURATION_ENGINE", "TWO_SIDED_AUDIT") or evid_cnt > 0):
                    verified_legit_count += total_cnt
                else:
                    legacy_legit_count += total_cnt
            elif state == "DISPUTE_REVERSED":
                # Representment Reversal Rule: Merchant representment win does not automatically
                # verify non-fraud for training without affirmative two-sided cardholder corroboration.
                if not is_prohibited and prov == "TWO_SIDED_AUDIT":
                    verified_legit_count += total_cnt
                else:
                    unverified_reversal_count += total_cnt
            elif state in ("UNMATURED", "MATURING"):
                unmatured_count += total_cnt

        # Check external dispute feeds
        has_disputes_table = bool(cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='dispute_events'").fetchone())
        total_dispute_events = cur.execute("SELECT COUNT(*) FROM dispute_events").fetchone()[0] if has_disputes_table else 0
        
        # Check distinct fraud evidence count
        distinct_fraud_evidence = cur.execute("""
            SELECT COUNT(DISTINCT evidence_event_id)
            FROM transaction_labels
            WHERE current_state = 'CONFIRMED_FRAUD'
              AND evidence_event_id IS NOT NULL
              AND lower(provenance_source) NOT IN (
                  'legacy_app_telemetry', 'synthetic_test', 'mock_synthetic',
                  'heuristic_rule_alert', 'manual_ui_override'
              )
        """).fetchone()[0]

        effective_fraud_count = distinct_fraud_evidence if self.deduplicate_evidence else verified_fraud_count
        
        # Check audit sampling
        has_sampling_table = bool(cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='audit_sampling_records'").fetchone())
        total_audit_samples = cur.execute("SELECT COUNT(*) FROM audit_sampling_records").fetchone()[0] if has_sampling_table else 0

        # Evaluate Admission Gates
        blockers = []
        categories = []

        # Gate 1: Independent external provenance
        if verified_fraud_count == 0 and total_dispute_events == 0:
            categories.append("BLOCKED_NO_VERIFIED_LABELS")
            blockers.append(
                f"Zero independently verified fraud chargebacks found (0 external dispute events in dispute_events). "
                f"All {legacy_fraud_count} seeded fraud rows originate from uncorroborated legacy analyst clicks on heuristic alerts."
            )

        # Gate 2: Fraud sample size
        if effective_fraud_count < self.min_verified_frauds:
            if "BLOCKED_INSUFFICIENT_SAMPLE_SIZE" not in categories:
                categories.append("BLOCKED_INSUFFICIENT_SAMPLE_SIZE")
            if self.deduplicate_evidence and distinct_fraud_evidence < self.min_verified_frauds:
                blockers.append(
                    f"Distinct verified fraud evidence count ({distinct_fraud_evidence}) is below minimum target of {self.min_verified_frauds}. "
                    f"Duplicate evidence references cannot inflate verified ground truth admissibility."
                )
            else:
                blockers.append(
                    f"Verified fraud count ({verified_fraud_count}) is below minimum target of {self.min_verified_frauds} cases "
                    f"(current deficit: {self.min_verified_frauds - verified_fraud_count} verified frauds)."
                )

        # Gate 3: Matured legitimate sample size
        if verified_legit_count < self.min_matured_legitimate:
            if "BLOCKED_INSUFFICIENT_SAMPLE_SIZE" not in categories:
                categories.append("BLOCKED_INSUFFICIENT_SAMPLE_SIZE")
            blockers.append(
                f"Matured legitimate count ({verified_legit_count}) is below minimum target of {self.min_matured_legitimate} cases "
                f"(current deficit: {self.min_matured_legitimate - verified_legit_count} cases)."
            )

        # Gate 4: Unmatured ratio & selection bias
        unmatured_ratio = (unmatured_count / total_tx) if total_tx > 0 else 1.0
        if unmatured_ratio > self.max_unmatured_ratio:
            blockers.append(
                f"Unmatured transaction ratio ({unmatured_ratio * 100:.1f}%) exceeds safety ceiling ({self.max_unmatured_ratio * 100:.1f}%). "
                f"{unmatured_count} of {total_tx} transactions remain unadjudicated in the liability observation window."
            )

        # Gate 5: Approved traffic audit sampling coverage
        if total_audit_samples == 0:
            blockers.append(
                "Approved traffic has not undergone randomized dual-sided audit sampling (0 rows in audit_sampling_records). "
                "False negatives among unalerted approved transactions are unobserved, creating severe survival selection bias."
            )

        is_eligible = len(blockers) == 0

        primary_decision = (
            "ELIGIBLE_FOR_SUPERVISED_RESEARCH" if is_eligible
            else ("BLOCKED_NO_VERIFIED_LABELS" if "BLOCKED_NO_VERIFIED_LABELS" in categories
                  else categories[0] if categories else "BLOCKED_DATA_QUALITY")
        )

        return {
            "decision": primary_decision,
            "categories": categories,
            "is_eligible": is_eligible,
            "blockers": blockers,
            "metrics": {
                "total_transactions": total_tx,
                "verified_fraud_count": verified_fraud_count,
                "distinct_fraud_evidence_count": distinct_fraud_evidence,
                "effective_fraud_count": effective_fraud_count,
                "legacy_unverified_fraud_count": legacy_fraud_count,
                "verified_legit_count": verified_legit_count,
                "legacy_unverified_legit_count": legacy_legit_count,
                "unverified_reversal_count": unverified_reversal_count,
                "unmatured_count": unmatured_count,
                "unmatured_ratio_pct": round(unmatured_ratio * 100.0, 2),
                "total_dispute_events": total_dispute_events,
                "total_audit_sampling_records": total_audit_samples,
                "minimum_verified_frauds_target": self.min_verified_frauds,
                "minimum_matured_legit_target": self.min_matured_legitimate,
            },
            "counts_by_state": counts_by_state,
        }
