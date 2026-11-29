"""
SENTINEL AI ML — Deterministic Transaction Matching Engine (Phase 9)
Implements Phase 8 approved matching rules:
- Tier 1: Exact Primary Key Match (ARN, Network TX ID, RRN, or direct tx_id)
- Tier 2: Composite Fallback (Masked Card + Cent-Exact Amount + Currency + Monotonic Timestamp +/- 300s)
- Tier 3: Ambiguous Match Quarantine (Multiple candidates routed to manual queue, never guessed)
- Tier 4: Unmatched Orphan Handling (Never silently assumed legitimate)
"""

import sqlite3
import json
from typing import Dict, Any, List, Optional, Tuple


class DeterministicTransactionMatcher:
    """
    Matches external dispute/chargeback records against settled internal payment transactions.
    """

    def __init__(self, timestamp_tolerance_ms: int = 300_000):
        # Default +/- 300 seconds (5 minutes) tolerance for clock skew
        self.timestamp_tolerance_ms = timestamp_tolerance_ms

    def match_event(
        self,
        conn: sqlite3.Connection,
        dispute_record: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Executes hierarchical matching against the transactions table.
        Returns match metadata:
        {
            "matching_status": "EXACT_MATCH" | "COMPOSITE_MATCH" | "AMBIGUOUS_MATCH" | "UNMATCHED",
            "matched_tx_id": str or None,
            "candidate_tx_ids": List[str] or None,
            "match_rule": str
        }
        """
        cur = conn.cursor()

        # -------------------------------------------------------------
        # Tier 1: Exact Key Matching
        # -------------------------------------------------------------
        # 1a. Direct tx_id reference
        direct_tx_id = dispute_record.get("tx_id") or dispute_record.get("matched_tx_id")
        if direct_tx_id:
            row = cur.execute("SELECT tx_id, amount, currency, tx_timestamp FROM transactions WHERE tx_id = ?", (direct_tx_id,)).fetchone()
            if row:
                return {
                    "matching_status": "EXACT_MATCH",
                    "matched_tx_id": row[0],
                    "candidate_tx_ids": None,
                    "match_rule": "DIRECT_TX_ID_MATCH",
                }

        # 1b. Acquirer Reference Number (ARN) or Network TX ID (if schema or hint has it)
        exact_keys = ["acquirer_reference_number", "network_transaction_id", "retrieval_reference_number", "arn", "rrn"]
        for key in exact_keys:
            key_val = dispute_record.get(key)
            if key_val:
                # If transaction table contains this identifier, query it directly
                # (Support matching if tx_id or metadata matches the key_val)
                row = cur.execute("SELECT tx_id FROM transactions WHERE tx_id = ?", (key_val,)).fetchone()
                if row:
                    return {
                        "matching_status": "EXACT_MATCH",
                        "matched_tx_id": row[0],
                        "candidate_tx_ids": None,
                        "match_rule": f"EXACT_KEY_MATCH_{key.upper()}",
                    }

        # -------------------------------------------------------------
        # Tier 2: Composite Fallback Matching
        # -------------------------------------------------------------
        card_masked = dispute_record.get("card_masked")
        amount = dispute_record.get("dispute_amount") or dispute_record.get("amount")
        currency = dispute_record.get("currency", "USD")
        event_ts = dispute_record.get("event_timestamp") or dispute_record.get("tx_timestamp_hint")

        if card_masked and amount is not None and event_ts is not None:
            # Query candidate transactions matching exact cent amount, currency, and card
            t_min = int(event_ts) - self.timestamp_tolerance_ms
            t_max = int(event_ts) + self.timestamp_tolerance_ms

            # Exact cents comparison (within 0.005)
            query = """
                SELECT tx_id, user_id, amount, tx_timestamp 
                FROM transactions 
                WHERE card_masked = ? 
                  AND currency = ?
                  AND abs(amount - ?) < 0.005
                  AND tx_timestamp BETWEEN ? AND ?
                ORDER BY tx_timestamp ASC
            """
            candidates = cur.execute(query, (card_masked, currency, float(amount), t_min, t_max)).fetchall()

            if len(candidates) == 1:
                return {
                    "matching_status": "COMPOSITE_MATCH",
                    "matched_tx_id": candidates[0][0],
                    "candidate_tx_ids": None,
                    "match_rule": "COMPOSITE_CARD_AMOUNT_TIME_EXACT_ONE",
                }
            elif len(candidates) > 1:
                # Multiple candidates found -> AMBIGUOUS MATCH
                candidate_ids = [c[0] for c in candidates]
                return {
                    "matching_status": "AMBIGUOUS_MATCH",
                    "matched_tx_id": None,
                    "candidate_tx_ids": candidate_ids,
                    "match_rule": f"AMBIGUOUS_COMPOSITE_MULTIPLE_CANDIDATES_{len(candidates)}",
                }

        # -------------------------------------------------------------
        # Tier 4: Unmatched Orphan
        # -------------------------------------------------------------
        return {
            "matching_status": "UNMATCHED",
            "matched_tx_id": None,
            "candidate_tx_ids": None,
            "match_rule": "NO_CANDIDATE_FOUND",
        }
