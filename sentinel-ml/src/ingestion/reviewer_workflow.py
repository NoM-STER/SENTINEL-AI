"""
SENTINEL AI ML — Reviewer Workflow & Evidence Management Engine (Phase 14)
Operationalizes dual-sided human review and evidence association:
- Fetches pending review queues (audit-sampled clean traffic, ambiguous dispute matches).
- Enforces mandatory independent evidence references for conclusive labels.
- Transitions label states with full audit logging in label_lifecycle_history.
- Handles dispute reversals (merchant representment wins).
- Distinguishes independently supported labels from legacy UI telemetry or heuristic verdicts.
"""

import json
import sqlite3
import time
import uuid
from typing import Dict, Any, List, Optional, Tuple

from src.ingestion.label_lifecycle import LabelLifecycleEngine


DISALLOWED_GENERIC_EVIDENCE = {
    "", "none", "n/a", "na", "unknown", "null", "test", "pending", "default", "undefined"
}


class ReviewerWorkflowEngine:
    """
    Manages forensic review queues, evidence attachment, ambiguous dispute resolution,
    and auditable state transitions for verified training label collection.
    """

    def __init__(self, lifecycle_engine: Optional[LabelLifecycleEngine] = None):
        self.lifecycle = lifecycle_engine or LabelLifecycleEngine()

    def get_pending_audit_samples(
        self,
        conn: sqlite3.Connection,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """
        Retrieves approved transactions selected for randomized dual-sided audit review
        that are currently awaiting forensic review.
        """
        cur = conn.cursor()
        query = """
            SELECT a.tx_id, t.amount, t.currency, t.tx_timestamp, t.verdict,
                   a.sampling_stratum, a.configured_probability, a.inverse_probability_weight,
                   a.selection_timestamp, a.audit_review_status,
                   l.current_state, l.provenance_source
            FROM audit_sampling_records a
            JOIN transactions t ON a.tx_id = t.tx_id
            LEFT JOIN transaction_labels l ON a.tx_id = l.tx_id
            WHERE a.random_selection_outcome = 1
              AND a.audit_review_status = 'PENDING'
            ORDER BY a.selection_timestamp ASC
            LIMIT ?
        """
        rows = cur.execute(query, (limit,)).fetchall()
        results = []
        for r in rows:
            results.append({
                "tx_id": r[0],
                "amount": float(r[1]),
                "currency": r[2],
                "tx_timestamp": int(r[3]),
                "verdict": r[4],
                "sampling_stratum": r[5],
                "configured_probability": float(r[6]),
                "inverse_probability_weight": float(r[7]),
                "selection_timestamp": int(r[8]),
                "audit_review_status": r[9],
                "current_label_state": r[10],
                "current_provenance": r[11],
            })
        return results

    def get_ambiguous_disputes(
        self,
        conn: sqlite3.Connection,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """
        Retrieves incoming external dispute events quarantined due to ambiguous matching.
        """
        cur = conn.cursor()
        query = """
            SELECT event_id, source, source_event_id, dispute_amount, currency,
                   reason_code, event_timestamp, candidate_tx_ids, outcome_status, batch_id
            FROM dispute_events
            WHERE matching_status = 'AMBIGUOUS_MATCH'
            ORDER BY event_timestamp ASC
            LIMIT ?
        """
        rows = cur.execute(query, (limit,)).fetchall()
        results = []
        for r in rows:
            candidates = []
            if r[7]:
                try:
                    candidates = json.loads(r[7])
                except Exception:
                    candidates = [r[7]]

            results.append({
                "event_id": r[0],
                "source": r[1],
                "source_event_id": r[2],
                "dispute_amount": float(r[3]),
                "currency": r[4],
                "reason_code": r[5],
                "event_timestamp": int(r[6]),
                "candidate_tx_ids": candidates,
                "outcome_status": r[8],
                "batch_id": r[9],
            })
        return results

    def validate_evidence_reference(self, evidence_reference: Optional[str]) -> str:
        """
        Validates that an independent evidence reference is present, non-empty,
        and not a placeholder or generic string.
        """
        if not evidence_reference:
            raise ValueError(
                "EVIDENCE_REQUIRED: Conclusive review decisions require an independent corroborating evidence reference "
                "(e.g., chargeback document ID, customer-signed affidavit, police report ID)."
            )

        cleaned = evidence_reference.strip()
        if cleaned.lower() in DISALLOWED_GENERIC_EVIDENCE or len(cleaned) < 4:
            raise ValueError(
                f"EVIDENCE_INVALID: '{evidence_reference}' is too generic or invalid. "
                "Must provide a traceable documentary evidence reference."
            )
        return cleaned

    def record_audit_review_decision(
        self,
        conn: sqlite3.Connection,
        tx_id: str,
        reviewer_id: str,
        decision: str,
        evidence_reference: str,
        notes: Optional[str] = None,
        timestamp_ms: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Records a human review decision for an audit-sampled transaction.
        Enforces independent documentary corroboration before updating ground-truth state.
        """
        valid_decisions = {
            "CONFIRMED_LEGITIMATE": (0, "TWO_SIDED_AUDIT"),
            "CONFIRMED_FRAUD": (1, "TWO_SIDED_AUDIT"),
            "UNRESOLVED_INSUFFICIENT_EVIDENCE": (None, "UNRESOLVED_AUDIT"),
        }

        if decision not in valid_decisions:
            raise ValueError(
                f"Invalid review decision: {decision}. Must be one of {list(valid_decisions.keys())}"
            )

        if not reviewer_id or not reviewer_id.strip():
            raise ValueError("Reviewer ID is mandatory for audit accountability.")

        # Conclusive decisions strictly require valid evidence references
        cleaned_evidence = None
        if decision in ("CONFIRMED_LEGITIMATE", "CONFIRMED_FRAUD"):
            cleaned_evidence = self.validate_evidence_reference(evidence_reference)
        else:
            cleaned_evidence = evidence_reference.strip() if evidence_reference else "UNRESOLVED_INSUFFICIENT_EVIDENCE"

        cur = conn.cursor()
        t_now = timestamp_ms or int(time.time() * 1000)

        # 1. Verify transaction exists and fetch monetary details
        tx_row = cur.execute("SELECT amount, currency, tx_timestamp FROM transactions WHERE tx_id = ?", (tx_id,)).fetchone()
        if not tx_row:
            raise ValueError(f"Transaction not found in database: {tx_id}")

        tx_amount, tx_currency, tx_ts = float(tx_row[0]), str(tx_row[1]), int(tx_row[2])

        # 2. Check audit sampling record
        sample_row = cur.execute("SELECT audit_review_status, random_selection_outcome FROM audit_sampling_records WHERE tx_id = ?", (tx_id,)).fetchone()
        if not sample_row:
            raise ValueError(f"Transaction {tx_id} does not have an audit_sampling_records entry.")

        # 3. Register evidence event in dispute_events to ensure 100% referential integrity
        audit_event_id = f"AUDIT-EVT-{uuid.uuid4().hex[:12].upper()}"
        cur.execute("""
            INSERT INTO dispute_events (
                event_id, source, source_event_id, matched_tx_id,
                matching_status, dispute_amount, currency, reason_code,
                event_timestamp, ingestion_timestamp, outcome_status, resolution_metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            audit_event_id,
            "two_sided_analyst_review",
            cleaned_evidence,
            tx_id,
            "EXACT_MATCH",
            tx_amount,
            tx_currency,
            "FORENSIC_AUDIT_VERIFICATION",
            t_now,
            t_now,
            decision,
            json.dumps({
                "reviewer_id": reviewer_id.strip(),
                "evidence_reference": cleaned_evidence,
                "notes": notes or "",
                "reviewed_at": t_now,
            }),
        ))

        # 4. Transition label lifecycle state
        num_label, provenance = valid_decisions[decision]
        transition_reason = f"Dual-sided audit ({decision}): {notes or 'Documentary evidence verified'}"
        self.lifecycle.transition_label_state(
            conn=conn,
            tx_id=tx_id,
            new_state=decision,
            numeric_label=num_label,
            transition_reason=transition_reason,
            provenance_source=provenance,
            evidence_event_id=audit_event_id,
            actor=reviewer_id.strip(),
            transition_timestamp=t_now,
        )

        # 5. Update audit review status
        new_review_status = "COMPLETED" if decision != "UNRESOLVED_INSUFFICIENT_EVIDENCE" else "UNRESOLVED"
        cur.execute("""
            UPDATE audit_sampling_records
            SET audit_review_status = ?
            WHERE tx_id = ?
        """, (new_review_status, tx_id))

        return {
            "tx_id": tx_id,
            "review_decision": decision,
            "numeric_label": num_label,
            "provenance_source": provenance,
            "evidence_event_id": audit_event_id,
            "evidence_reference": cleaned_evidence,
            "reviewer_id": reviewer_id.strip(),
            "audit_review_status": new_review_status,
            "timestamp_ms": t_now,
        }

    def resolve_ambiguous_dispute(
        self,
        conn: sqlite3.Connection,
        event_id: str,
        chosen_tx_id: Optional[str],
        reviewer_id: str,
        rationale: str,
        timestamp_ms: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Resolves an ambiguous dispute match by assigning a verified transaction match
        or confirming no match exists in the database.
        """
        cur = conn.cursor()
        t_now = timestamp_ms or int(time.time() * 1000)

        # 1. Fetch dispute event
        row = cur.execute("""
            SELECT event_id, dispute_amount, outcome_status, candidate_tx_ids, matching_status
            FROM dispute_events
            WHERE event_id = ?
        """, (event_id,)).fetchone()

        if not row:
            raise ValueError(f"Dispute event not found: {event_id}")

        if row[4] != "AMBIGUOUS_MATCH":
            raise ValueError(f"Dispute event {event_id} is not in AMBIGUOUS_MATCH status (current: {row[4]})")

        outcome_status = row[2]

        if not chosen_tx_id or chosen_tx_id.upper() in ("NONE", "NO_MATCH", "UNRESOLVED"):
            # Quarantined as unmatchable
            cur.execute("""
                UPDATE dispute_events
                SET matching_status = 'UNRESOLVED_NO_MATCH',
                    resolution_metadata = ?
                WHERE event_id = ?
            """, (
                json.dumps({
                    "reviewer_id": reviewer_id,
                    "resolution": "UNRESOLVED_NO_MATCH",
                    "rationale": rationale,
                    "timestamp": t_now,
                }),
                event_id,
            ))
            return {
                "event_id": event_id,
                "resolution": "UNRESOLVED_NO_MATCH",
                "matched_tx_id": None,
                "reviewer_id": reviewer_id,
            }

        # Verify chosen transaction exists
        tx_exists = bool(cur.execute("SELECT 1 FROM transactions WHERE tx_id = ?", (chosen_tx_id,)).fetchone())
        if not tx_exists:
            raise ValueError(f"Selected transaction {chosen_tx_id} does not exist in transactions table.")

        # Update dispute event with resolution
        cur.execute("""
            UPDATE dispute_events
            SET matched_tx_id = ?,
                matching_status = 'RESOLVED_BY_REVIEWER',
                resolution_metadata = ?
            WHERE event_id = ?
        """, (
            chosen_tx_id,
            json.dumps({
                "reviewer_id": reviewer_id,
                "resolution": "RESOLVED_BY_REVIEWER",
                "rationale": rationale,
                "timestamp": t_now,
            }),
            event_id,
        ))

        # Reconcile label for chosen transaction
        self.lifecycle.reconcile_dispute_event(
            conn=conn,
            tx_id=chosen_tx_id,
            dispute_event_id=event_id,
            outcome_status=outcome_status,
            provenance="EXTERNAL_DISPUTE_FEED",
            event_timestamp=t_now,
        )

        return {
            "event_id": event_id,
            "resolution": "RESOLVED_BY_REVIEWER",
            "matched_tx_id": chosen_tx_id,
            "outcome_status": outcome_status,
            "reviewer_id": reviewer_id,
        }

    def record_dispute_reversal(
        self,
        conn: sqlite3.Connection,
        tx_id: str,
        dispute_event_id: str,
        reviewer_id: str,
        evidence_reference: str,
        rationale: str,
        timestamp_ms: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Records a dispute reversal (merchant representment overturn) where an initial
        fraud claim was successfully challenged and overturned with proof of delivery.
        """
        cur = conn.cursor()
        t_now = timestamp_ms or int(time.time() * 1000)
        cleaned_evidence = self.validate_evidence_reference(evidence_reference)

        # 1. Update dispute event outcome
        cur.execute("""
            UPDATE dispute_events
            SET outcome_status = 'DISPUTE_REVERSED',
                resolution_metadata = ?
            WHERE event_id = ?
        """, (
            json.dumps({
                "reversal_reviewer_id": reviewer_id,
                "reversal_evidence": cleaned_evidence,
                "rationale": rationale,
                "reversed_at": t_now,
            }),
            dispute_event_id,
        ))

        # 2. Transition label state to DISPUTE_REVERSED (label = 0)
        transition_reason = f"Dispute reversed (Representment Win): {rationale} [Ref: {cleaned_evidence}]"
        self.lifecycle.transition_label_state(
            conn=conn,
            tx_id=tx_id,
            new_state="DISPUTE_REVERSED",
            numeric_label=0,
            transition_reason=transition_reason,
            provenance_source="DISPUTE_REVERSAL",
            evidence_event_id=dispute_event_id,
            actor=reviewer_id,
            transition_timestamp=t_now,
        )

        return {
            "tx_id": tx_id,
            "dispute_event_id": dispute_event_id,
            "new_state": "DISPUTE_REVERSED",
            "numeric_label": 0,
            "provenance_source": "DISPUTE_REVERSAL",
            "evidence_reference": cleaned_evidence,
            "reviewer_id": reviewer_id,
            "timestamp_ms": t_now,
        }
