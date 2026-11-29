"""
SENTINEL AI ML — Approved-Transaction Audit Sampling Controller (Phase 9)
Implements Phase 8 approved sampling policy:
- Stratified Bernoulli sampling for approved transactions:
  - High-value stratum (>= $500): 3.0% sampling probability (IPW = 33.33)
  - Standard stratum (< $500): 1.0% baseline sampling probability (IPW = 100.0)
- Deterministic reproducibility via configurable random seed.
- Idempotent record keeping: avoids re-evaluating already sampled transactions.
- Decouples sampling selection from fraud classification.
"""

import sqlite3
import random
import time
from typing import Dict, Any, Optional, Tuple, List


class AuditSamplingController:
    """
    Controls randomized dual-sided audit sampling on approved payment traffic.
    """

    def __init__(
        self,
        base_probability: float = 0.010,
        high_value_threshold: float = 500.0,
        high_value_probability: float = 0.030,
        random_seed: Optional[int] = 42,
    ):
        self.base_probability = base_probability
        self.high_value_threshold = high_value_threshold
        self.high_value_probability = high_value_probability
        self.random_seed = random_seed
        self.rng = random.Random(random_seed) if random_seed is not None else random.Random()

    def set_seed(self, seed: int) -> None:
        """Sets random seed for reproducible sampling experiments."""
        self.random_seed = seed
        self.rng = random.Random(seed)

    def determine_stratum_and_prob(self, amount: float, verdict: str = "APPROVED") -> Tuple[str, float]:
        """Calculates sampling stratum and inclusion probability."""
        v_upper = verdict.upper() if verdict else "APPROVED"
        if v_upper in ("CHALLENGE_3DS", "AUTO_BLOCKED"):
            # Alerts are selected at 100% rate
            stratum = "CHALLENGED_ALERT" if v_upper == "CHALLENGE_3DS" else "BLOCKED_ALERT"
            return stratum, 1.0

        if amount >= self.high_value_threshold:
            return "HIGH_VALUE_APPROVED", self.high_value_probability
        return "LOW_VALUE_APPROVED", self.base_probability

    def sample_transaction(
        self,
        conn: sqlite3.Connection,
        tx_id: str,
        amount: float,
        verdict: str = "APPROVED",
        timestamp_ms: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Evaluates an approved transaction for random audit sampling.
        Idempotent: if already evaluated, returns existing record without re-sampling.
        """
        if not tx_id or not str(tx_id).strip():
            raise ValueError("INELIGIBLE_TRANSACTION: Missing or empty transaction identifier (tx_id).")

        if amount is None or float(amount) < 0.0:
            raise ValueError(f"INELIGIBLE_TRANSACTION: Invalid transaction amount ({amount}). Must be non-negative.")

        cur = conn.cursor()

        # Check existing sampling record
        existing = cur.execute(
            "SELECT sampling_stratum, configured_probability, random_selection_outcome, random_draw_value, inverse_probability_weight, audit_review_status FROM audit_sampling_records WHERE tx_id = ?",
            (tx_id,)
        ).fetchone()

        if existing:
            return {
                "tx_id": tx_id,
                "is_newly_evaluated": False,
                "sampling_stratum": existing[0],
                "configured_probability": existing[1],
                "random_selection_outcome": existing[2],
                "random_draw_value": existing[3],
                "inverse_probability_weight": existing[4],
                "audit_review_status": existing[5],
            }

        stratum, p_inclusion = self.determine_stratum_and_prob(amount, verdict)

        # Draw uniform random variable U ~ Uniform(0, 1)
        draw = self.rng.random()
        selected = 1 if draw < p_inclusion else 0
        ipw = float(1.0 / p_inclusion) if p_inclusion > 0 else 1.0
        t_now = timestamp_ms or int(time.time() * 1000)

        # Selected transactions enter PENDING review; unselected transactions are EXEMPT
        review_status = "PENDING" if selected == 1 else "EXEMPT"

        # 1. Insert audit sampling record
        cur.execute("""
            INSERT INTO audit_sampling_records (
                tx_id, sampling_stratum, configured_probability,
                random_selection_outcome, random_draw_value,
                inverse_probability_weight, selection_timestamp, audit_review_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (tx_id, stratum, p_inclusion, selected, draw, ipw, t_now, review_status))

        # 2. Update transaction_labels flags
        cur.execute("""
            UPDATE transaction_labels
            SET is_audit_sample = ?,
                inclusion_probability = ?,
                inverse_probability_weight = ?
            WHERE tx_id = ?
        """, (selected, p_inclusion, ipw, tx_id))

        return {
            "tx_id": tx_id,
            "is_newly_evaluated": True,
            "sampling_stratum": stratum,
            "configured_probability": p_inclusion,
            "random_selection_outcome": selected,
            "random_draw_value": draw,
            "inverse_probability_weight": ipw,
            "audit_review_status": review_status,
        }

    def process_unsampled_approved_batch(
        self,
        conn: sqlite3.Connection,
        limit: int = 1000,
    ) -> Dict[str, Any]:
        """
        Identifies approved transactions without audit sampling records and applies sampling.
        """
        cur = conn.cursor()
        query = """
            SELECT t.tx_id, t.amount, t.verdict, t.tx_timestamp
            FROM transactions t
            LEFT JOIN audit_sampling_records a ON t.tx_id = a.tx_id
            WHERE a.tx_id IS NULL AND t.verdict = 'APPROVED'
            LIMIT ?
        """
        rows = cur.execute(query, (limit,)).fetchall()

        sampled_count = 0
        evaluated_count = 0

        for tx_id, amt, verd, ts in rows:
            res = self.sample_transaction(conn, tx_id, float(amt), verd, int(ts))
            evaluated_count += 1
            if res["random_selection_outcome"] == 1:
                sampled_count += 1

        conn.commit()

        return {
            "evaluated_count": evaluated_count,
            "selected_for_audit_count": sampled_count,
            "effective_sampling_rate": float(sampled_count / evaluated_count) if evaluated_count > 0 else 0.0,
        }
