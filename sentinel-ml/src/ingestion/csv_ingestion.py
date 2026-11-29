"""
SENTINEL AI ML — CSV Dispute Batch Ingestion Engine (Phase 9)
Implements Phase 8 approved ingestion protocol:
- Validates headers, field types, currencies, timestamps, and outcome enums.
- Generates actionable row-level validation errors for malformed records.
- Idempotent duplicate-batch detection using SHA-256 file checksums.
- Deterministic matching and lifecycle reconciliation.
- Atomic transaction management: prevents inconsistent partial writes.
- Produces comprehensive IngestionSummary report.
"""

import os
import csv
import re
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Set

from src.ingestion.matching import DeterministicTransactionMatcher
from src.ingestion.label_lifecycle import LabelLifecycleEngine


REQUIRED_HEADERS = {
    "event_id",
    "source",
    "source_event_id",
    "event_timestamp",
    "dispute_amount",
    "currency",
    "reason_code",
    "outcome_status",
}

VALID_OUTCOME_STATUSES = {
    "CONFIRMED_FRAUD",
    "DISPUTED_PENDING",
    "DISPUTE_REVERSED",
    "CONFIRMED_LEGITIMATE",
}


FORBIDDEN_SENSITIVE_HEADERS = {
    "cvv", "cvv2", "cvc", "cid", "pin", "ssn", "social_security",
    "password", "secret", "pan", "card_number", "full_pan",
    "unmasked_pan", "unmasked_card", "security_code"
}

FORBIDDEN_NORMALIZED_HEADERS = {
    "cvv", "cvv2", "cvc", "cvc2", "cid", "pin", "ssn", "socialsecurity",
    "password", "secret", "pan", "cardnumber", "fullpan",
    "unmaskedpan", "unmaskedcard", "securitycode", "ccnum", "creditcard"
}

MAX_INGESTION_FILE_SIZE_BYTES: int = 50 * 1024 * 1024  # 50 MB
MAX_INGESTION_COLUMNS: int = 50
MAX_FIELD_LENGTH: int = 4096
MAX_IDENTIFIER_LENGTH: int = 128

UNMASKED_PAN_REGEX = re.compile(r'\b(?:\d[ -]*?){13,19}\b')


def is_luhn_valid(digits_str: str) -> bool:
    """Verifies Luhn checksum (ISO/IEC 7812-1) for a string of numeric digits."""
    if not (13 <= len(digits_str) <= 19) or not digits_str.isdigit():
        return False
    digits = [int(c) for c in digits_str]
    checksum = 0
    reverse_digits = digits[::-1]
    for i, d in enumerate(reverse_digits):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


def contains_unmasked_pan_or_credential(val: Any) -> bool:
    """Detects unmasked payment card credentials in arbitrary string fields."""
    if val is None:
        return False
    s = str(val).strip()
    match = UNMASKED_PAN_REGEX.search(s)
    if match:
        matched_str = match.group(0)
        digits_only = re.sub(r'\D', '', matched_str)
        if 13 <= len(digits_only) <= 19:
            if is_luhn_valid(digits_only):
                return True
            if digits_only[0] == '4':  # Visa
                return True
            if len(digits_only) >= 2 and 51 <= int(digits_only[:2]) <= 55:  # Mastercard
                return True
            if len(digits_only) >= 4 and 2221 <= int(digits_only[:4]) <= 2720:  # Mastercard 2-series
                return True
            if digits_only[:2] in ('34', '37'):  # Amex
                return True
            if digits_only[:4] == '6011' or digits_only[:2] == '65':  # Discover
                return True
    return False


def is_formula_injection(val: Any) -> bool:
    """Detects spreadsheet formula injection characters (=, @, +, \t, \r, or non-numeric -)."""
    if val is None:
        return False
    s = str(val).strip()
    if not s:
        return False
    if s.startswith(('=', '@', '\t', '\r', '+')):
        return True
    if s.startswith('-') and len(s) > 1 and not (s[1].isdigit() or s[1] == '.'):
        return True
    return False


def contains_control_characters(val: Any) -> bool:
    """Detects ASCII control characters (< 32, 127) or null bytes in string fields."""
    if val is None:
        return False
    s = str(val)
    return any(ord(c) < 32 and c not in ('\t', '\n', '\r') for c in s) or any(ord(c) == 127 for c in s)


def mask_sensitive_string(raw_val: Any) -> str:
    """Sanitizes potential card numbers or credentials for safe quarantine logging."""
    if raw_val is None:
        return ""
    s = str(raw_val).strip()
    digits_only = re.sub(r'\D', '', s)
    if len(digits_only) >= 12:
        return f"•••• •••• •••• {digits_only[-4:]}"
    return s


def compute_file_sha256(filepath: str) -> str:
    """Computes SHA-256 digest of a file for idempotent batch tracking."""
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


class DisputeBatchIngestionEngine:
    """
    Parses, validates, matches, and persists batch dispute CSV feeds into SQLite.
    """

    def __init__(
        self,
        matcher: Optional[DeterministicTransactionMatcher] = None,
        lifecycle: Optional[LabelLifecycleEngine] = None,
    ):
        self.matcher = matcher or DeterministicTransactionMatcher()
        self.lifecycle = lifecycle or LabelLifecycleEngine()

    def ingest_csv_file(
        self,
        conn: sqlite3.Connection,
        csv_filepath: str,
        force_reprocess: bool = False,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """
        Ingests a CSV dispute batch into the database inside a transactional unit of work.
        If dry_run=True, performs all validations and matching without committing mutations.
        """
        path = Path(csv_filepath).resolve()
        if not path.exists():
            raise FileNotFoundError(f"CSV batch file not found: {path}")

        file_size = path.stat().st_size
        if file_size > MAX_INGESTION_FILE_SIZE_BYTES:
            raise ValueError(f"File size exceeds maximum allowed ingestion limit (50MB): {file_size} bytes")

        file_checksum = compute_file_sha256(str(path))
        file_name = path.name
        cur = conn.cursor()

        # 1. Duplicate Batch Detection
        existing_batch = cur.execute(
            "SELECT batch_id, status, total_rows, accepted_events FROM batch_ingestion_records WHERE file_checksum_sha256 = ?",
            (file_checksum,)
        ).fetchone()

        if existing_batch and not force_reprocess and existing_batch[1] == "SUCCESS":
            return {
                "batch_id": existing_batch[0],
                "file_name": file_name,
                "file_checksum": file_checksum,
                "status": "DUPLICATE_BATCH_SKIPPED",
                "message": "Batch with identical SHA-256 checksum has already been successfully ingested.",
                "total_rows": existing_batch[2],
                "accepted_events": existing_batch[3],
                "duplicate_events": 0,
                "rejected_rows": 0,
                "unmatched_events": 0,
                "ambiguous_matches": 0,
                "resolved_matches": existing_batch[3],
                "row_errors": [],
            }

        batch_id = f"BATCH-{time.strftime('%Y%m%d%H%M%S')}-{file_checksum[:8]}"
        t_ingest = int(time.time() * 1000)

        # 2. Parse and Validate CSV Rows
        try:
            with open(path, "rb") as bf:
                head_chunk = bf.read(65536)
                if b'\x00' in head_chunk:
                    raise ValueError(f"Malformed CSV syntax in file {file_name}: Embedded null byte detected.")

            with open(path, "r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                raw_fieldnames = reader.fieldnames or []

                # Excessive column count check
                if len(raw_fieldnames) > MAX_INGESTION_COLUMNS:
                    raise ValueError(f"CSV header validation failed. Excessive column count: {len(raw_fieldnames)} columns (maximum permitted is {MAX_INGESTION_COLUMNS}).")

                # Duplicate headers check
                norm_headers = [re.sub(r'[\s_\-]', '', str(h).lower()) for h in raw_fieldnames if h is not None]
                if len(norm_headers) != len(set(norm_headers)):
                    seen = set()
                    dupes = set()
                    for item in norm_headers:
                        if item in seen:
                            dupes.add(item)
                        seen.add(item)
                    raise ValueError(f"CSV header validation failed. Duplicate headers detected: {sorted(list(dupes))}")

                # Prohibited sensitive credential screening (invariant to case, whitespace, hyphens)
                for h in raw_fieldnames:
                    if h:
                        h_clean = str(h).strip().lower()
                        h_norm = re.sub(r'[\s_\-]', '', h_clean)
                        if h_clean in FORBIDDEN_SENSITIVE_HEADERS or h_norm in FORBIDDEN_NORMALIZED_HEADERS:
                            raise ValueError(
                                f"PRIVACY VIOLATION: Forbidden sensitive credential column '{str(h).strip()}' detected in dispute CSV headers. "
                                "Raw payment credentials and security secrets are strictly barred from ingestion."
                            )

                fieldnames = set(raw_fieldnames)

                missing_headers = REQUIRED_HEADERS - fieldnames
                if missing_headers:
                    raise ValueError(f"CSV header validation failed. Missing required columns: {sorted(list(missing_headers))}")

                rows = list(reader)
        except (UnicodeDecodeError, UnicodeError) as e:
            raise ValueError(f"Invalid file encoding: File '{file_name}' is not valid UTF-8: {str(e)}") from e
        except csv.Error as e:
            raise ValueError(f"Malformed CSV syntax in file {file_name}: {str(e)}") from e

        total_rows = len(rows)
        accepted_events = 0
        duplicate_events = 0
        rejected_rows = 0
        unmatched_events = 0
        ambiguous_matches = 0
        resolved_matches = 0
        row_errors = []

        seen_batch_keys = set()
        valid_events_to_persist = []

        for row_idx, row in enumerate(rows, start=1):
            # Row level validation
            is_valid, err_msg, cleaned_record = self._validate_row(row, row_idx)
            if not is_valid:
                rejected_rows += 1
                sanitized_payload = self._sanitize_row_for_quarantine(row)
                row_errors.append({"row": row_idx, "error": err_msg, "payload": sanitized_payload})
                continue

            source = cleaned_record["source"]
            source_evt_id = cleaned_record["source_event_id"]
            dedup_key = (source, source_evt_id)

            # Check intra-batch duplicate
            if dedup_key in seen_batch_keys:
                duplicate_events += 1
                sanitized_payload = self._sanitize_row_for_quarantine(row)
                row_errors.append({"row": row_idx, "error": f"Duplicate event within batch: {dedup_key}", "payload": sanitized_payload})
                continue
            seen_batch_keys.add(dedup_key)

            # Check database duplicate
            db_dup = cur.execute(
                "SELECT event_id FROM dispute_events WHERE source = ? AND source_event_id = ?",
                (source, source_evt_id)
            ).fetchone()
            if db_dup:
                duplicate_events += 1
                continue

            # 3. Match against settled transactions
            match_res = self.matcher.match_event(conn, cleaned_record)
            cleaned_record["matching_status"] = match_res["matching_status"]
            cleaned_record["matched_tx_id"] = match_res["matched_tx_id"]
            cleaned_record["candidate_tx_ids"] = json.dumps(match_res["candidate_tx_ids"]) if match_res["candidate_tx_ids"] else None
            cleaned_record["batch_id"] = batch_id
            cleaned_record["ingestion_timestamp"] = t_ingest

            if match_res["matching_status"] in ("EXACT_MATCH", "COMPOSITE_MATCH"):
                resolved_matches += 1
            elif match_res["matching_status"] == "AMBIGUOUS_MATCH":
                ambiguous_matches += 1
            else:
                unmatched_events += 1

            valid_events_to_persist.append(cleaned_record)
            accepted_events += 1

        # 4. Dry-Run Check: Return proposed changes without mutating database
        if dry_run:
            conn.rollback()
            batch_status = "DRY_RUN_SUCCESS" if rejected_rows == 0 else "DRY_RUN_PARTIAL_SUCCESS"
            return {
                "batch_id": batch_id,
                "file_name": file_name,
                "file_checksum": file_checksum,
                "status": batch_status,
                "is_dry_run": True,
                "total_rows": total_rows,
                "accepted_events": accepted_events,
                "duplicate_events": duplicate_events,
                "rejected_rows": rejected_rows,
                "unmatched_events": unmatched_events,
                "ambiguous_matches": ambiguous_matches,
                "resolved_matches": resolved_matches,
                "proposed_inserts_dispute_events": len(valid_events_to_persist),
                "proposed_label_updates": resolved_matches,
                "proposed_quarantined_events": unmatched_events + ambiguous_matches,
                "row_errors": row_errors,
            }

        # 5. Atomic Database Persistence
        try:
            # Insert batch audit record first to satisfy foreign key constraints
            batch_status = "SUCCESS" if rejected_rows == 0 else "PARTIAL_SUCCESS"
            cur.execute("""
                INSERT INTO batch_ingestion_records (
                    batch_id, file_name, file_checksum_sha256, source,
                    ingestion_timestamp, status, total_rows, accepted_events,
                    duplicate_events, rejected_rows, unmatched_events,
                    ambiguous_matches, resolved_matches, error_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                batch_id, file_name, file_checksum,
                valid_events_to_persist[0]["source"] if valid_events_to_persist else "MIXED",
                t_ingest, batch_status, total_rows, accepted_events,
                duplicate_events, rejected_rows, unmatched_events,
                ambiguous_matches, resolved_matches,
                json.dumps(row_errors[:50]) if row_errors else None
            ))

            # Insert valid dispute events
            for evt in valid_events_to_persist:
                cur.execute("""
                    INSERT INTO dispute_events (
                        event_id, source, source_event_id, matched_tx_id,
                        matching_status, candidate_tx_ids, dispute_amount,
                        currency, reason_code, event_timestamp, ingestion_timestamp,
                        outcome_status, batch_id, resolution_metadata
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    evt["event_id"], evt["source"], evt["source_event_id"],
                    evt["matched_tx_id"], evt["matching_status"], evt["candidate_tx_ids"],
                    evt["dispute_amount"], evt["currency"], evt["reason_code"],
                    evt["event_timestamp"], evt["ingestion_timestamp"], evt["outcome_status"],
                    evt["batch_id"], evt.get("resolution_metadata")
                ))

                # Reconcile lifecycle if transaction was resolved
                if evt["matched_tx_id"]:
                    self.lifecycle.reconcile_dispute_event(
                        conn=conn,
                        matched_tx_id=evt["matched_tx_id"],
                        dispute_event=evt,
                    )

            conn.commit()
        except Exception as e:
            conn.rollback()
            raise RuntimeError(f"Database write transaction failed during batch ingestion: {str(e)}") from e

        return {
            "batch_id": batch_id,
            "file_name": file_name,
            "file_checksum": file_checksum,
            "status": batch_status,
            "total_rows": total_rows,
            "accepted_events": accepted_events,
            "duplicate_events": duplicate_events,
            "rejected_rows": rejected_rows,
            "unmatched_events": unmatched_events,
            "ambiguous_matches": ambiguous_matches,
            "resolved_matches": resolved_matches,
            "row_errors": row_errors,
        }

    def _sanitize_row_for_quarantine(self, raw_row: Dict[str, Any]) -> Dict[str, Any]:
        """Creates an audit-safe sanitized copy of a rejected dispute row."""
        sanitized = {}
        for k, v in raw_row.items():
            if k is None:
                continue
            k_lower = str(k).lower()
            s_val = str(v) if v is not None else ""
            if any(term in k_lower for term in ("card", "pan", "account", "token", "secret", "cvv")):
                sanitized[k] = mask_sensitive_string(v)
            elif contains_unmasked_pan_or_credential(s_val):
                sanitized[k] = mask_sensitive_string(v)
            else:
                sanitized[k] = v
        return sanitized

    def _validate_row(self, row: Dict[str, Any], row_idx: int) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """Validates fields, types, and constraints for a single CSV record."""
        cleaned = dict(row)

        # 0. Global Field Length and Control Characters Check
        for col_k, col_v in row.items():
            if col_v is not None:
                s_val = str(col_v)
                if len(s_val) > MAX_FIELD_LENGTH:
                    return False, f"Field '{col_k}' exceeds maximum allowed length of {MAX_FIELD_LENGTH} characters", None
                if contains_control_characters(s_val):
                    return False, f"Control characters or null bytes detected in field '{col_k}'", None

        # 1. event_id
        event_id = str(row.get("event_id", "")).strip()
        if not event_id:
            return False, "Missing event_id", None
        if len(event_id) > MAX_IDENTIFIER_LENGTH:
            return False, f"event_id exceeds maximum length of {MAX_IDENTIFIER_LENGTH} characters", None
        if is_formula_injection(event_id):
            return False, "Formula-like spreadsheet payload detected in 'event_id'", None
        if contains_unmasked_pan_or_credential(event_id):
            return False, "PRIVACY VIOLATION - Unmasked payment credential detected in 'event_id'", None

        # 2. source
        source = str(row.get("source", "")).strip().lower()
        if not source:
            return False, "Missing source identifier", None
        if is_formula_injection(source):
            return False, "Formula-like spreadsheet payload detected in 'source'", None

        # 3. source_event_id
        source_event_id = str(row.get("source_event_id", "")).strip()
        if not source_event_id:
            return False, "Missing source_event_id", None
        if len(source_event_id) > MAX_IDENTIFIER_LENGTH:
            return False, f"source_event_id exceeds maximum length of {MAX_IDENTIFIER_LENGTH} characters", None
        if is_formula_injection(source_event_id):
            return False, "Formula-like spreadsheet payload detected in 'source_event_id'", None
        if contains_unmasked_pan_or_credential(source_event_id):
            return False, "PRIVACY VIOLATION - Unmasked payment credential detected in 'source_event_id'", None

        # 4. Amount validation
        raw_amt = row.get("dispute_amount")
        if raw_amt is None or str(raw_amt).strip() == "":
            return False, "Missing dispute_amount", None
        raw_amt_str = str(raw_amt).strip()
        if raw_amt_str.startswith(('=', '@', '\t', '\r')):
            return False, "Formula-like spreadsheet payload detected in 'dispute_amount'", None
        try:
            amt = float(raw_amt_str)
            if amt <= 0.0 or not (amt == amt) or amt == float("inf") or amt == float("-inf"):
                return False, f"Non-positive, infinite, or NaN dispute_amount: {amt}", None
            if amt < 0.01:
                return False, f"Dispute amount {amt} below minimum precision (0.01)", None
            if amt > 100000000.0:
                return False, f"Dispute amount {amt} exceeds maximum threshold (100,000,000.00)", None
            cleaned["dispute_amount"] = round(amt, 2)
        except (ValueError, TypeError):
            return False, f"Invalid numeric dispute_amount: {raw_amt}", None

        # 5. Currency validation (3-letter uppercase)
        curr = str(row.get("currency", "")).strip().upper()
        if len(curr) != 3 or not curr.isalpha():
            return False, f"Invalid 3-letter currency code: '{curr}'", None
        cleaned["currency"] = curr

        # 6. Timestamp validation
        raw_ts = row.get("event_timestamp")
        if raw_ts is None or str(raw_ts).strip() == "":
            return False, "Missing event_timestamp", None
        try:
            ts_str = str(raw_ts).strip()
            if "." in ts_str:
                return False, f"Ambiguous float event_timestamp '{raw_ts}'", None
            ts = int(ts_str)
            if ts <= 0:
                return False, f"Non-positive event_timestamp: {ts}", None
            if ts > 4102444800000:
                return False, f"event_timestamp exceeds plausible range (year 2100): {ts}", None
            cleaned["event_timestamp"] = ts
        except (ValueError, TypeError):
            return False, f"Invalid integer event_timestamp: {raw_ts}", None

        # 7. Outcome status validation
        status = str(row.get("outcome_status", "")).strip().upper()
        if status not in VALID_OUTCOME_STATUSES:
            return False, f"Invalid outcome_status '{status}'. Must be one of {sorted(list(VALID_OUTCOME_STATUSES))}", None
        cleaned["outcome_status"] = status

        # 8. Optional fields: reason_code, matched_tx_id, card_masked
        raw_reason = str(row.get("reason_code", "UNKNOWN")).strip()
        if is_formula_injection(raw_reason):
            return False, "Formula-like spreadsheet payload detected in 'reason_code'", None
        cleaned["reason_code"] = raw_reason

        raw_card = row.get("card_masked")
        if raw_card is not None and str(raw_card).strip() != "":
            card_str = str(raw_card).strip()
            if is_formula_injection(card_str):
                return False, "Formula-like spreadsheet payload detected in 'card_masked'", None
            if contains_unmasked_pan_or_credential(card_str):
                return False, "PRIVACY VIOLATION - Unmasked payment credential detected in 'card_masked'", None

        cleaned["event_id"] = event_id
        cleaned["source"] = source
        cleaned["source_event_id"] = source_event_id
        return True, None, cleaned
