"""
SENTINEL AI ML — Verified Data Collection Operations Reporter (Phase 14)
Inspects SQLite database telemetry and generates repeatable operational reports:
- Ingestion batch status, row counts, and error summaries.
- External dispute event matching distribution and outcomes.
- Randomized audit sampling execution and review status.
- Label lifecycle states and evidence provenance matrix.
- Phase 11 admission gates evaluation against targets (>= 250 frauds, >= 2,500 legit).
"""

import sqlite3
from typing import Dict, Any, List, Optional
from src.ingestion.admission_gates import NativeDatasetAdmissionGates


class VerifiedDataOperationsReporter:
    """
    Generates structured telemetry audits and operational markdown reports
    from SENTINEL AI SQLite database instances.
    """

    def __init__(self, admission_gates: Optional[NativeDatasetAdmissionGates] = None):
        self.admission_gates = admission_gates or NativeDatasetAdmissionGates()

    def generate_operational_audit(self, conn: sqlite3.Connection) -> Dict[str, Any]:
        """
        Extracts comprehensive operational metrics from database tables.
        Operates cleanly in read-only mode with zero mutations.
        """
        cur = conn.cursor()

        # 1. Transactions overview
        total_tx = cur.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]

        # Check Schema V1 tables
        existing_tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        has_schema_v1 = "transaction_labels" in existing_tables

        if not has_schema_v1:
            return {
                "schema_version": 0,
                "total_transactions": total_tx,
                "is_schema_v1_active": False,
                "error": "Database lacks Schema V1 tables (transaction_labels not present).",
            }

        user_version = cur.execute("PRAGMA user_version").fetchone()[0]

        # 2. Batch ingestion records
        batches_rows = cur.execute("""
            SELECT status, COUNT(*), SUM(total_rows), SUM(accepted_events),
                   SUM(duplicate_events), SUM(rejected_rows), SUM(unmatched_events),
                   SUM(ambiguous_matches), SUM(resolved_matches)
            FROM batch_ingestion_records
            GROUP BY status
        """).fetchall()

        batches_by_status = {}
        total_batches = 0
        total_batch_rows = 0
        total_accepted_events = 0
        total_duplicate_events = 0
        total_rejected_rows = 0

        for r in batches_rows:
            st = r[0]
            cnt = r[1]
            total_batches += cnt
            total_batch_rows += r[2] or 0
            total_accepted_events += r[3] or 0
            total_duplicate_events += r[4] or 0
            total_rejected_rows += r[5] or 0
            batches_by_status[st] = {
                "count": cnt,
                "total_rows": r[2] or 0,
                "accepted_events": r[3] or 0,
                "duplicate_events": r[4] or 0,
                "rejected_rows": r[5] or 0,
                "unmatched_events": r[6] or 0,
                "ambiguous_matches": r[7] or 0,
                "resolved_matches": r[8] or 0,
            }

        # 3. Dispute events
        dispute_matching_rows = cur.execute("""
            SELECT matching_status, COUNT(*)
            FROM dispute_events
            GROUP BY matching_status
        """).fetchall()
        disputes_by_matching = {r[0]: r[1] for r in dispute_matching_rows}

        dispute_outcome_rows = cur.execute("""
            SELECT outcome_status, COUNT(*)
            FROM dispute_events
            GROUP BY outcome_status
        """).fetchall()
        disputes_by_outcome = {r[0]: r[1] for r in dispute_outcome_rows}

        total_disputes = sum(disputes_by_matching.values())

        # 4. Audit sampling records
        sampling_stratum_rows = cur.execute("""
            SELECT sampling_stratum, random_selection_outcome, COUNT(*),
                   AVG(configured_probability), AVG(inverse_probability_weight)
            FROM audit_sampling_records
            GROUP BY sampling_stratum, random_selection_outcome
        """).fetchall()

        stratum_stats = {}
        total_evaluated_samples = 0
        total_selected_for_audit = 0

        for strat, outcome, cnt, avg_p, avg_ipw in sampling_stratum_rows:
            total_evaluated_samples += cnt
            if outcome == 1:
                total_selected_for_audit += cnt

            key = f"{strat} (selected={outcome})"
            stratum_stats[key] = {
                "count": cnt,
                "avg_configured_prob": round(avg_p, 4) if avg_p else 0.0,
                "avg_ipw": round(avg_ipw, 2) if avg_ipw else 0.0,
            }

        review_status_rows = cur.execute("""
            SELECT audit_review_status, COUNT(*)
            FROM audit_sampling_records
            WHERE random_selection_outcome = 1
            GROUP BY audit_review_status
        """).fetchall()
        audit_review_status_counts = {r[0]: r[1] for r in review_status_rows}

        # 5. Label states and provenance matrix
        labels_matrix_rows = cur.execute("""
            SELECT current_state, provenance_source, numeric_label,
                   COUNT(*),
                   SUM(CASE WHEN evidence_event_id IS NOT NULL THEN 1 ELSE 0 END)
            FROM transaction_labels
            GROUP BY current_state, provenance_source, numeric_label
        """).fetchall()

        labels_matrix = {}
        total_labeled_transactions = 0
        total_with_evidence = 0

        for state, prov, num_lbl, cnt, evid_cnt in labels_matrix_rows:
            total_labeled_transactions += cnt
            total_with_evidence += (evid_cnt or 0)
            key = f"{state} | {prov}"
            labels_matrix[key] = {
                "state": state,
                "provenance": prov,
                "numeric_label": num_lbl,
                "count": cnt,
                "with_independent_evidence": evid_cnt or 0,
            }

        # 6. Admission gates evaluation
        admission_report = self.admission_gates.evaluate_database(conn)

        return {
            "user_version": user_version,
            "total_transactions": total_tx,
            "batch_ingestion": {
                "total_batches": total_batches,
                "total_rows": total_batch_rows,
                "accepted_events": total_accepted_events,
                "duplicate_events": total_duplicate_events,
                "rejected_rows": total_rejected_rows,
                "by_status": batches_by_status,
            },
            "dispute_events": {
                "total_events": total_disputes,
                "by_matching_status": disputes_by_matching,
                "by_outcome_status": disputes_by_outcome,
            },
            "audit_sampling": {
                "total_evaluated": total_evaluated_samples,
                "total_selected_for_audit": total_selected_for_audit,
                "effective_rate_pct": round(total_selected_for_audit / total_evaluated_samples * 100.0, 2) if total_evaluated_samples > 0 else 0.0,
                "by_stratum": stratum_stats,
                "review_status": audit_review_status_counts,
            },
            "labels_and_provenance": {
                "total_records": total_labeled_transactions,
                "total_with_independent_evidence": total_with_evidence,
                "matrix": labels_matrix,
            },
            "admission_gates": admission_report,
        }

    def generate_markdown_report(self, conn: sqlite3.Connection) -> str:
        """
        Renders a comprehensive, auditable Markdown operational report.
        """
        audit = self.generate_operational_audit(conn)
        if not audit.get("is_schema_v1_active", True):
            return f"# SENTINEL AI Operational Data Report\n\n**Error**: {audit.get('error')}\n"

        adm = audit["admission_gates"]
        metrics = adm.get("metrics", {})

        md = []
        md.append("# SENTINEL AI — Verified Data Collection Operations Report")
        md.append("")
        md.append(f"**Database Schema Version**: `user_version = {audit['user_version']}`  ")
        md.append(f"**Total Transactions Stored**: `{audit['total_transactions']:,}`  ")
        md.append(f"**Overall Admission Gate Status**: `{adm.get('decision', 'UNKNOWN')}`  ")
        md.append(f"**Training Eligibility**: `{'ELIGIBLE' if adm.get('is_eligible') else 'BLOCKED'}`  ")
        md.append("")
        md.append("---")
        md.append("")
        md.append("## 1. Admission Gate Scorecard")
        md.append("")
        md.append("| Gate Parameter | Current Count | Target Threshold | Status | Gap |")
        md.append("|---|---|---|---|---|")

        v_fraud = metrics.get("verified_fraud_count", 0)
        t_fraud = metrics.get("minimum_verified_frauds_target", 250)
        s_fraud = "PASSED" if v_fraud >= t_fraud else "BLOCKED"
        gap_fraud = max(0, t_fraud - v_fraud)
        md.append(f"| **Verified Fraud Cases** (Independent Evidence) | `{v_fraud:,}` | `{t_fraud:,}` | **{s_fraud}** | `{gap_fraud:,}` cases needed |")

        v_legit = metrics.get("verified_legit_count", 0)
        t_legit = metrics.get("minimum_matured_legit_target", 2500)
        s_legit = "PASSED" if v_legit >= t_legit else "BLOCKED"
        gap_legit = max(0, t_legit - v_legit)
        md.append(f"| **Matured Legitimate Cases** (Full Horizon / Audit) | `{v_legit:,}` | `{t_legit:,}` | **{s_legit}** | `{gap_legit:,}` cases needed |")

        unmatured_pct = metrics.get("unmatured_ratio_pct", 0.0)
        s_unmatured = "PASSED" if unmatured_pct <= 90.0 else "BLOCKED"
        md.append(f"| **Unmatured Transaction Ratio** | `{unmatured_pct:.1f}%` | `≤ 90.0%` | **{s_unmatured}** | Exceeds maturation threshold |")

        total_disputes = metrics.get("total_dispute_events", 0)
        s_disputes = "PASSED" if total_disputes > 0 else "NO EVIDENCE"
        md.append(f"| **External Dispute Feed Events** | `{total_disputes:,}` | `> 0` | **{s_disputes}** | 0 external dispute files ingested |")

        total_sampling = metrics.get("total_audit_sampling_records", 0)
        s_sampling = "PASSED" if total_sampling > 0 else "PENDING"
        md.append(f"| **Random Audit Sampling Records** | `{total_sampling:,}` | `> 0` | **{s_sampling}** | 0 transactions sampled |")

        md.append("")
        md.append("### Active Gate Blockers:")
        blockers = adm.get("blockers", [])
        if blockers:
            for b in blockers:
                md.append(f"- ❌ {b}")
        else:
            md.append("- ✅ Zero active admission blockers.")

        md.append("")
        md.append("---")
        md.append("")
        md.append("## 2. Ingestion Batches & Dispute Feeds")
        md.append("")
        b_info = audit["batch_ingestion"]
        md.append(f"- **Total Batches Processed**: `{b_info['total_batches']}`")
        md.append(f"- **Total Rows Ingested**: `{b_info['total_rows']}`")
        md.append(f"- **Accepted Events**: `{b_info['accepted_events']}`")
        md.append(f"- **Duplicate Batches / Events**: `{b_info['duplicate_events']}`")
        md.append(f"- **Rejected Rows**: `{b_info['rejected_rows']}`")

        d_info = audit["dispute_events"]
        md.append(f"- **Total Dispute Events**: `{d_info['total_events']}`")
        if d_info["by_matching_status"]:
            md.append("  - **Matching Breakdown**:")
            for k, v in d_info["by_matching_status"].items():
                md.append(f"    - `{k}`: {v}")
        if d_info["by_outcome_status"]:
            md.append("  - **Outcome Status Breakdown**:")
            for k, v in d_info["by_outcome_status"].items():
                md.append(f"    - `{k}`: {v}")

        md.append("")
        md.append("---")
        md.append("")
        md.append("## 3. Approved-Transaction Audit Sampling Telemetry")
        md.append("")
        s_info = audit["audit_sampling"]
        md.append(f"- **Total Approved Transactions Evaluated**: `{s_info['total_evaluated']}`")
        md.append(f"- **Selected for Dual-Sided Review**: `{s_info['total_selected_for_audit']}` ({s_info['effective_rate_pct']}%)")
        if s_info["by_stratum"]:
            md.append("  - **Sampling Strata Details**:")
            for k, v in s_info["by_stratum"].items():
                md.append(f"    - `{k}`: count={v['count']}, prob={v['avg_configured_prob']}, ipw={v['avg_ipw']}")
        if s_info["review_status"]:
            md.append("  - **Audit Review Queue Status**:")
            for k, v in s_info["review_status"].items():
                md.append(f"    - `{k}`: {v}")

        md.append("")
        md.append("---")
        md.append("")
        md.append("## 4. Ground-Truth Labels & Provenance Matrix")
        md.append("")
        md.append("| Label State | Provenance Source | Numeric Label | Total Records | With Independent Evidence |")
        md.append("|---|---|---|---|---|")
        l_info = audit["labels_and_provenance"]
        for k, v in l_info["matrix"].items():
            num_str = str(v['numeric_label']) if v['numeric_label'] is not None else "NULL (Unresolved)"
            md.append(f"| `{v['state']}` | `{v['provenance']}` | `{num_str}` | `{v['count']:,}` | `{v['with_independent_evidence']:,}` |")

        md.append("")
        return "\n".join(md)
