"""
SENTINEL AI ML — Label Lifecycle & State Machine Engine (Phase 9)
Implements Phase 8 approved label state machine:
- 7 Lifecycle States: UNMATURED, MATURING, CONFIRMED_LEGITIMATE, DISPUTED_PENDING,
  CONFIRMED_FRAUD, UNRESOLVED_INSUFFICIENT_EVIDENCE, DISPUTE_REVERSED.
- Configurable payment rail maturation evaluation.
- Auditable dispute reconciliation and conflicting outcome resolution.
- Enforces zero use of heuristic verdicts as ground-truth labels.
"""

import sqlite3
import json
import time
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
import yaml


DEFAULT_HORIZONS = {
    "credit_card_present_chip": 45,
    "credit_card_not_present_ecommerce": 90,
    "debit_card_pos_pin": 45,
    "ach_direct_debit_consumer": 60,
    "ach_direct_debit_corporate": 5,
    "domestic_wire_transfer": 3,
    "international_wire_swift": 7,
    "conservative_default": 90,
}


class LabelLifecycleEngine:
    """
    Manages state transitions, observation window maturation, and dispute reconciliations.
    """

    def __init__(self, spec_path: Optional[str] = None):
        self.horizons = DEFAULT_HORIZONS.copy()
        if spec_path and Path(spec_path).exists():
            with open(spec_path, "r", encoding="utf-8") as f:
                spec = yaml.safe_load(f)
                if "maturation_horizons_days" in spec:
                    self.horizons.update(spec["maturation_horizons_days"])

    def get_rail_maturation_days(self, payment_rail: str = "credit_card_not_present_ecommerce") -> int:
        """Returns the required observation maturation horizon in days for a payment rail."""
        return self.horizons.get(payment_rail, self.horizons.get("conservative_default", 90))

    def evaluate_maturation(
        self,
        conn: sqlite3.Connection,
        as_of_timestamp_ms: int,
        payment_rail: str = "credit_card_not_present_ecommerce",
    ) -> Dict[str, Any]:
        """
        Evaluates transactions currently in UNMATURED or MATURING state against the rail horizon.
        Transitions clean transactions to CONFIRMED_LEGITIMATE once maturity horizon has elapsed.
        """
        cur = conn.cursor()
        horizon_days = self.get_rail_maturation_days(payment_rail)
        horizon_ms = horizon_days * 24 * 3600 * 1000
        min_maturing_ms = 30 * 24 * 3600 * 1000

        # Select all transactions not in conclusive terminal state (e.g. UNMATURED or MATURING)
        # Transactions with active or confirmed disputes must NEVER mature to CONFIRMED_LEGITIMATE
        query = """
            SELECT t.tx_id, t.tx_timestamp, l.current_state, l.numeric_label
            FROM transactions t
            LEFT JOIN transaction_labels l ON t.tx_id = l.tx_id
            WHERE (l.current_state IN ('UNMATURED', 'MATURING') OR l.current_state IS NULL)
              AND NOT EXISTS (
                  SELECT 1 FROM dispute_events d 
                  WHERE d.matched_tx_id = t.tx_id 
                    AND d.outcome_status IN ('DISPUTED_PENDING', 'CONFIRMED_FRAUD')
              )
        """
        rows = cur.execute(query).fetchall()

        matured_to_legit = []
        progressed_to_maturing = []

        for tx_id, tx_ts, current_state, _ in rows:
            age_ms = as_of_timestamp_ms - int(tx_ts)
            curr = current_state or "UNMATURED"

            if age_ms >= horizon_ms:
                # Matured past full dispute horizon without dispute -> CONFIRMED_LEGITIMATE
                self.transition_label_state(
                    conn=conn,
                    tx_id=tx_id,
                    new_state="CONFIRMED_LEGITIMATE",
                    numeric_label=0,
                    transition_reason=f"Matured past {horizon_days}-day liability horizon without dispute",
                    provenance_source="MATURATION_ENGINE",
                    evidence_event_id=None,
                    actor="MATURATION_ENGINE",
                    transition_timestamp=as_of_timestamp_ms,
                )
                matured_to_legit.append(tx_id)
            elif age_ms >= min_maturing_ms and curr == "UNMATURED":
                # Progressed into active maturation window
                self.transition_label_state(
                    conn=conn,
                    tx_id=tx_id,
                    new_state="MATURING",
                    numeric_label=None,
                    transition_reason="Age >= 30 days, entered active dispute maturation window",
                    provenance_source="MATURATION_ENGINE",
                    evidence_event_id=None,
                    actor="MATURATION_ENGINE",
                    transition_timestamp=as_of_timestamp_ms,
                )
                progressed_to_maturing.append(tx_id)

        return {
            "as_of_timestamp_ms": as_of_timestamp_ms,
            "rail": payment_rail,
            "horizon_days": horizon_days,
            "matured_to_legitimate_count": len(matured_to_legit),
            "progressed_to_maturing_count": len(progressed_to_maturing),
        }

    def transition_label_state(
        self,
        conn: sqlite3.Connection,
        tx_id: str,
        new_state: str,
        numeric_label: Optional[int],
        transition_reason: str,
        provenance_source: str,
        evidence_event_id: Optional[str] = None,
        actor: str = "SYSTEM",
        transition_timestamp: Optional[int] = None,
    ) -> None:
        """
        Executes an atomic lifecycle transition, updating transaction_labels and logging history.
        """
        valid_states = {
            "UNMATURED": None,
            "MATURING": None,
            "CONFIRMED_LEGITIMATE": 0,
            "DISPUTED_PENDING": None,
            "CONFIRMED_FRAUD": 1,
            "UNRESOLVED_INSUFFICIENT_EVIDENCE": None,
            "DISPUTE_REVERSED": 0,
        }
        if new_state not in valid_states:
            raise ValueError(f"Invalid label state: {new_state}. Must be one of {list(valid_states.keys())}")

        # Ensure numeric label matches semantic rule
        expected_numeric = valid_states[new_state]
        if expected_numeric is not None and numeric_label != expected_numeric:
            numeric_label = expected_numeric

        t_now = transition_timestamp or int(time.time() * 1000)
        cur = conn.cursor()

        # Get previous state
        prev_row = cur.execute("SELECT current_state FROM transaction_labels WHERE tx_id = ?", (tx_id,)).fetchone()
        previous_state = prev_row[0] if prev_row else None

        # 1. Update current label table
        cur.execute("""
            INSERT INTO transaction_labels (
                tx_id, current_state, numeric_label, provenance_source,
                evidence_event_id, last_updated_timestamp
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(tx_id) DO UPDATE SET
                current_state = excluded.current_state,
                numeric_label = excluded.numeric_label,
                provenance_source = excluded.provenance_source,
                evidence_event_id = excluded.evidence_event_id,
                last_updated_timestamp = excluded.last_updated_timestamp
        """, (tx_id, new_state, numeric_label, provenance_source, evidence_event_id, t_now))

        # 2. Append immutable lifecycle history record
        cur.execute("""
            INSERT INTO label_lifecycle_history (
                tx_id, previous_state, new_state, numeric_label,
                transition_reason, provenance_source, evidence_event_id,
                actor, transition_timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            tx_id, previous_state, new_state, numeric_label,
            transition_reason, provenance_source, evidence_event_id,
            actor, t_now
        ))

    def reconcile_dispute_event(
        self,
        conn: sqlite3.Connection,
        matched_tx_id: str,
        dispute_event: Dict[str, Any],
    ) -> None:
        """
        Reconciles a matched dispute event against the transaction's lifecycle state.
        Authoritative external financial outcomes override prior interim states.
        """
        outcome_status = dispute_event.get("outcome_status", "CONFIRMED_FRAUD")
        event_id = dispute_event["event_id"]
        source = dispute_event["source"]
        event_ts = dispute_event["event_timestamp"]
        reason_code = dispute_event.get("reason_code", "UNKNOWN")

        cur = conn.cursor()
        prev = cur.execute(
            "SELECT current_state, last_updated_timestamp FROM transaction_labels WHERE tx_id = ?",
            (matched_tx_id,)
        ).fetchone()

        # Terminal-State Protection:
        # An interim claim (DISPUTED_PENDING) must NEVER demote a definitive terminal outcome,
        # regardless of timestamp or notification delivery order.
        if prev:
            curr_state, last_ts = prev
            if curr_state in ("CONFIRMED_FRAUD", "DISPUTE_REVERSED", "CONFIRMED_LEGITIMATE") and outcome_status == "DISPUTED_PENDING":
                is_out_of_order = bool(last_ts and event_ts < last_ts)
                reason_msg = (
                    f"Out-of-order interim dispute received ({source}, reason: {reason_code}, ts: {event_ts}); retained current {curr_state}"
                    if is_out_of_order
                    else f"Interim dispute claim received ({source}, reason: {reason_code}, ts: {event_ts}); retained current {curr_state}"
                )
                cur.execute("""
                    INSERT INTO label_lifecycle_history (
                        tx_id, previous_state, new_state, numeric_label,
                        transition_reason, provenance_source, evidence_event_id,
                        actor, transition_timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    matched_tx_id, curr_state, curr_state,
                    1 if curr_state == "CONFIRMED_FRAUD" else (0 if curr_state in ("CONFIRMED_LEGITIMATE", "DISPUTE_REVERSED") else None),
                    reason_msg,
                    source, event_id, "DISPUTE_INGESTION_ENGINE", event_ts
                ))
                return

        if outcome_status == "CONFIRMED_FRAUD":
            self.transition_label_state(
                conn=conn,
                tx_id=matched_tx_id,
                new_state="CONFIRMED_FRAUD",
                numeric_label=1,
                transition_reason=f"Authoritative fraud dispute received ({source}, reason: {reason_code})",
                provenance_source=source,
                evidence_event_id=event_id,
                actor="DISPUTE_INGESTION_ENGINE",
                transition_timestamp=event_ts,
            )
        elif outcome_status == "DISPUTED_PENDING":
            self.transition_label_state(
                conn=conn,
                tx_id=matched_tx_id,
                new_state="DISPUTED_PENDING",
                numeric_label=None,
                transition_reason=f"Dispute claim initiated ({source}, reason: {reason_code})",
                provenance_source=source,
                evidence_event_id=event_id,
                actor="DISPUTE_INGESTION_ENGINE",
                transition_timestamp=event_ts,
            )
        elif outcome_status == "DISPUTE_REVERSED":
            self.transition_label_state(
                conn=conn,
                tx_id=matched_tx_id,
                new_state="DISPUTE_REVERSED",
                numeric_label=0,
                transition_reason=f"Merchant representment won; chargeback reversed ({source})",
                provenance_source=source,
                evidence_event_id=event_id,
                actor="DISPUTE_INGESTION_ENGINE",
                transition_timestamp=event_ts,
            )
        elif outcome_status == "CONFIRMED_LEGITIMATE":
            self.transition_label_state(
                conn=conn,
                tx_id=matched_tx_id,
                new_state="CONFIRMED_LEGITIMATE",
                numeric_label=0,
                transition_reason=f"Affirmed legitimate by customer/cardholder audit ({source})",
                provenance_source=source,
                evidence_event_id=event_id,
                actor="DISPUTE_INGESTION_ENGINE",
                transition_timestamp=event_ts,
            )
        else:
            self.transition_label_state(
                conn=conn,
                tx_id=matched_tx_id,
                new_state="UNRESOLVED_INSUFFICIENT_EVIDENCE",
                numeric_label=None,
                transition_reason=f"Dispute outcome unresolved ({outcome_status})",
                provenance_source=source,
                evidence_event_id=event_id,
                actor="DISPUTE_INGESTION_ENGINE",
                transition_timestamp=event_ts,
            )
