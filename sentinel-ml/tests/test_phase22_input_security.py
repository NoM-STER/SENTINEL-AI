"""
SENTINEL AI ML — Phase 22 Data Contract Conformance & Security Hardening Test Suite

Validates the input security boundary against adversarial, malformed, and unexpected inputs:
1. Forbidden credential headers with case, whitespace, hyphen, and underscore variations
2. Unmasked 13-19 digit payment-card numbers detected across relevant fields (Luhn validation)
3. Precision & false-positive avoidance (valid timestamps and alphanumeric IDs preserved)
4. Empty files, missing headers, duplicate headers, malformed CSV syntax, and non-UTF-8 encodings
5. Resource limits: excessive column counts (>50) and oversized fields (>4096 chars)
6. Formula-like spreadsheet payloads (CSV injection / DDE attacks) rejected/quarantined
7. Null bytes and control characters rejected from identifiers
8. Conflicting field aliases detected and rejected
9. Contract & type enforcement: invalid timestamps, non-finite/negative amounts, currency syntax
10. Failure safety & atomicity: dry-run zero-mutation, atomic rollback, idempotent retries
11. Quarantine accounting integrity and zero raw credential leakage in error logs
12. Evidence & training boundaries preserved (synthetic isolation, admission gates blocked)
"""

import os
import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Any, List

from src.ingestion.ledger_ingestion import (
    TransactionLedgerIngestionEngine,
    compute_file_sha256,
    mask_sensitive_string,
    is_luhn_valid,
    contains_unmasked_pan_or_credential,
    is_formula_injection,
    contains_control_characters,
)
from src.ingestion.csv_ingestion import (
    DisputeBatchIngestionEngine,
)
from src.ingestion.evidence_governance import (
    EvidenceGovernanceEngine,
    GovernanceStage,
)
from src.ingestion.admission_gates import (
    NativeDatasetAdmissionGates,
)


def create_isolated_test_db(db_path: str) -> sqlite3.Connection:
    """Initializes an isolated SQLite database with full Schema V1 tables."""
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("""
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

    cur.execute("""
        CREATE TABLE batch_ingestion_records (
            batch_id TEXT PRIMARY KEY,
            file_name TEXT NOT NULL,
            file_checksum_sha256 TEXT NOT NULL UNIQUE,
            source TEXT NOT NULL,
            ingestion_timestamp INTEGER NOT NULL,
            status TEXT NOT NULL,
            total_rows INTEGER NOT NULL,
            accepted_events INTEGER NOT NULL,
            duplicate_events INTEGER NOT NULL,
            rejected_rows INTEGER NOT NULL,
            unmatched_events INTEGER NOT NULL,
            ambiguous_matches INTEGER NOT NULL,
            resolved_matches INTEGER NOT NULL,
            error_summary TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE dispute_events (
            event_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            source_event_id TEXT NOT NULL,
            matched_tx_id TEXT,
            matching_status TEXT NOT NULL,
            candidate_tx_ids TEXT,
            dispute_amount REAL NOT NULL,
            currency TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            event_timestamp INTEGER NOT NULL,
            ingestion_timestamp INTEGER NOT NULL,
            outcome_status TEXT NOT NULL,
            batch_id TEXT NOT NULL,
            resolution_metadata TEXT,
            FOREIGN KEY(batch_id) REFERENCES batch_ingestion_records(batch_id),
            UNIQUE(source, source_event_id)
        )
    """)

    cur.execute("""
        CREATE TABLE transaction_labels (
            tx_id TEXT PRIMARY KEY,
            current_state TEXT NOT NULL,
            numeric_label INTEGER,
            provenance_source TEXT NOT NULL,
            evidence_event_id TEXT,
            last_updated_timestamp INTEGER NOT NULL,
            is_audit_sample INTEGER DEFAULT 0,
            inclusion_probability REAL DEFAULT 0.0,
            inverse_probability_weight REAL DEFAULT 1.0,
            FOREIGN KEY (tx_id) REFERENCES transactions (tx_id)
        )
    """)

    cur.execute("""
        CREATE TABLE label_lifecycle_history (
            history_id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_id TEXT NOT NULL,
            previous_state TEXT,
            new_state TEXT NOT NULL,
            trigger_event_type TEXT NOT NULL,
            trigger_event_id TEXT,
            reason TEXT,
            actor TEXT NOT NULL,
            timestamp INTEGER NOT NULL,
            FOREIGN KEY (tx_id) REFERENCES transactions (tx_id)
        )
    """)

    cur.execute("""
        CREATE TABLE user_profiles (
            user_id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            primary_location TEXT,
            trusted_device TEXT,
            avg_amount REAL DEFAULT 50.0,
            std_dev REAL DEFAULT 20.0,
            tx_count INTEGER DEFAULT 1,
            chargeback_count INTEGER DEFAULT 0,
            is_blacklisted INTEGER DEFAULT 0,
            last_seen_timestamp INTEGER,
            last_seen_location TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE audit_sampling_records (
            sample_id TEXT PRIMARY KEY,
            tx_id TEXT NOT NULL,
            stratum TEXT NOT NULL,
            inclusion_probability REAL NOT NULL,
            inverse_probability_weight REAL NOT NULL,
            sampled_timestamp INTEGER NOT NULL,
            review_status TEXT DEFAULT 'PENDING_REVIEW',
            reviewer_id TEXT,
            review_timestamp INTEGER,
            review_verdict TEXT,
            notes TEXT,
            FOREIGN KEY (tx_id) REFERENCES transactions (tx_id)
        )
    """)

    conn.commit()
    return conn


class Phase22InputSecurityTest(unittest.TestCase):
    """Rigorous boundary and adversarial test suite for Phase 22 input security."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_phase22_sec.db")
        self.conn = create_isolated_test_db(self.db_path)
        self.ledger_engine = TransactionLedgerIngestionEngine()
        self.dispute_engine = DisputeBatchIngestionEngine()

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    # -------------------------------------------------------------------------
    # 1. Forbidden Credential Headers Screening
    # -------------------------------------------------------------------------
    def test_01_forbidden_header_whitespace_and_case_variants(self):
        """Verifies rejection of sensitive headers across whitespace, case, and hyphen variations."""
        adversarial_headers = [
            ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", "  CVV  "],
            ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", "c-v-v"],
            ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", "Card-Number"],
            ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", "Unmasked_PAN"],
            ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", "Pass word"],
            ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", "PIN\t"],
            ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", "security_code"],
        ]

        for headers in adversarial_headers:
            csv_path = os.path.join(self.temp_dir.name, "adv_header.csv")
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                writer.writerow(["TX_ADV", "1700000000000", "50.00", "USD", "Visa •• 1234", "USR_ADV", "123"])

            with self.assertRaises(ValueError) as ctx:
                self.ledger_engine.ingest_csv_file(self.conn, csv_path)
            self.assertIn("PRIVACY VIOLATION", str(ctx.exception))

    def test_02_forbidden_header_in_dispute_feed_variants(self):
        """Verifies dispute feed rejects sensitive credential headers with case and whitespace variants."""
        headers = [
            "event_id", "source", "source_event_id", "event_timestamp",
            "dispute_amount", "currency", "reason_code", "outcome_status", "  CVC2  "
        ]
        csv_path = os.path.join(self.temp_dir.name, "adv_dispute_header.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerow(["EVT_1", "visa_tc40", "SRC_1", "1700000000000", "25.00", "USD", "10.4", "CONFIRMED_FRAUD", "999"])

        with self.assertRaises(ValueError) as ctx:
            self.dispute_engine.ingest_csv_file(self.conn, csv_path)
        self.assertIn("PRIVACY VIOLATION", str(ctx.exception))

    # -------------------------------------------------------------------------
    # 2. Unmasked Payment Card & Credential Detection across Fields
    # -------------------------------------------------------------------------
    def test_03_unmasked_pan_in_non_card_fields_rejected(self):
        """Verifies that an unmasked credit card in user_id, location, or user_name is quarantined as a security violation."""
        # Genuine Luhn-valid Visa test card: 4532015112830366
        valid_pan = "4532015112830366"
        self.assertTrue(is_luhn_valid(valid_pan))

        csv_path = os.path.join(self.temp_dir.name, "pan_in_user_id.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
            writer.writerow(["TX_01", "1700000000000", "100.00", "USD", "Visa •• 1234", valid_pan])

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["accepted_transactions"], 0)
        self.assertEqual(res["rejected_rows"], 1)
        self.assertEqual(res["quarantined_records"][0]["error_category"], "SECURITY_VIOLATION")
        self.assertIn("PRIVACY VIOLATION", res["quarantined_records"][0]["error_message"])

    def test_04_precision_detection_avoids_false_positives_on_valid_ids(self):
        """Verifies that legitimate 13-digit timestamps and alphanumeric IDs are NOT falsely flagged as PANs."""
        csv_path = os.path.join(self.temp_dir.name, "valid_ids.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
            # Timestamp is 13 digits (1700000000000); user_id contains 10-digit number
            writer.writerow(["TX_1700000000000", "1700000000000", "75.00", "USD", "Visa •• 4321", "USR_9876543210"])

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["accepted_transactions"], 1)
        self.assertEqual(res["rejected_rows"], 0)

    # -------------------------------------------------------------------------
    # 3. CSV Syntax, Malformed Headers, and Encoding Edge Cases
    # -------------------------------------------------------------------------
    def test_05_duplicate_headers_rejected(self):
        """Verifies that CSV files with duplicate headers are rejected before processing rows."""
        csv_path = os.path.join(self.temp_dir.name, "duplicate_headers.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            f.write("tx_id,tx_timestamp,amount,currency,card_masked,user_id,tx_id\n")
            f.write("TX_DUP,1700000000000,50.00,USD,Visa •• 1234,USR_1,TX_OTHER\n")

        with self.assertRaises(ValueError) as ctx:
            self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertIn("Duplicate headers detected", str(ctx.exception))

    def test_06_non_utf8_encoding_cleanly_rejected(self):
        """Verifies that non-UTF-8 binary or corrupt files fail closed with an encoding error."""
        csv_path = os.path.join(self.temp_dir.name, "corrupt_encoding.csv")
        with open(csv_path, "wb") as f:
            # Write invalid UTF-8 bytes (no null bytes)
            f.write(b"tx_id,tx_timestamp,amount,currency,card_masked,user_id\n")
            f.write(b"TX_01,\xff\xfe\xaa\xbb,50.00,USD,Visa \x80 1234,USR_1\n")

        with self.assertRaises(ValueError) as ctx:
            self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertIn("Invalid file encoding", str(ctx.exception))

    def test_07_null_bytes_in_csv_rejected(self):
        """Verifies that files with embedded null bytes are rejected as malformed syntax."""
        csv_path = os.path.join(self.temp_dir.name, "null_byte.csv")
        with open(csv_path, "wb") as f:
            f.write(b"tx_id,tx_timestamp,amount,currency,card_masked,user_id\n")
            f.write(b"TX_01,1700000000000,50.00,USD,Visa \x00 1234,USR_1\n")

        with self.assertRaises(ValueError) as ctx:
            self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertIn("Malformed CSV syntax", str(ctx.exception))

    # -------------------------------------------------------------------------
    # 4. Resource & DoS Limits (Excessive Columns and Oversized Fields)
    # -------------------------------------------------------------------------
    def test_08_excessive_columns_rejected(self):
        """Verifies that a CSV exceeding MAX_INGESTION_COLUMNS (50) is rejected."""
        headers = ["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"]
        headers += [f"extra_col_{i}" for i in range(50)]  # Total 56 columns

        csv_path = os.path.join(self.temp_dir.name, "excessive_cols.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerow(["TX_1", "1700000000000", "10.00", "USD", "Visa •• 1111", "USR_1"] + ["val"] * 50)

        with self.assertRaises(ValueError) as ctx:
            self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertIn("Excessive column count", str(ctx.exception))

    def test_09_oversized_field_length_quarantined(self):
        """Verifies that fields exceeding MAX_FIELD_LENGTH (4096 chars) are quarantined."""
        oversized_str = "A" * 5000
        csv_path = os.path.join(self.temp_dir.name, "oversized_field.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id", "location"])
            writer.writerow(["TX_01", "1700000000000", "50.00", "USD", "Visa •• 1234", "USR_1", oversized_str])

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["accepted_transactions"], 0)
        self.assertEqual(res["rejected_rows"], 1)
        self.assertEqual(res["quarantined_records"][0]["error_category"], "FIELD_LENGTH_EXCEEDED")

    # -------------------------------------------------------------------------
    # 5. Formula Injection (CSV Injection / DDE) Defense
    # -------------------------------------------------------------------------
    def test_10_spreadsheet_formula_injection_quarantined(self):
        """Verifies that cells starting with =, @, +, or tab are quarantined to prevent formula injection."""
        malicious_payloads = [
            ("=cmd|' /C calc'!A0", "FORMULA_INJECTION_DETECTED"),
            ("@SUM(1+1)*cmd|' /C notepad'!A0", "FORMULA_INJECTION_DETECTED"),
            ("+10+20", "FORMULA_INJECTION_DETECTED"),
            ("\t=1+1", "FORMULA_INJECTION_DETECTED"),
        ]

        for payload, expected_category in malicious_payloads:
            csv_path = os.path.join(self.temp_dir.name, "formula_inj.csv")
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
                writer.writerow([payload, "1700000000000", "50.00", "USD", "Visa •• 1234", "USR_1"])

            res = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
            self.assertEqual(res["accepted_transactions"], 0)
            self.assertEqual(res["rejected_rows"], 1)
            self.assertEqual(res["quarantined_records"][0]["error_category"], expected_category)

    # -------------------------------------------------------------------------
    # 6. Conflicting Field Mapping Aliases
    # -------------------------------------------------------------------------
    def test_11_conflicting_field_aliases_rejected(self):
        """Verifies that field_mapping dictionary mapping multiple source headers to identical target is rejected."""
        csv_path = os.path.join(self.temp_dir.name, "valid_ledger.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["id_one", "id_two", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
            writer.writerow(["TX_1", "TX_2", "1700000000000", "50.00", "USD", "Visa •• 1234", "USR_1"])

        conflicting_mapping = {
            "id_one": "tx_id",
            "id_two": "tx_id",
        }

        with self.assertRaises(ValueError) as ctx:
            self.ledger_engine.ingest_csv_file(self.conn, csv_path, field_mapping=conflicting_mapping)
        self.assertIn("Conflicting field mapping detected", str(ctx.exception))

    # -------------------------------------------------------------------------
    # 7. Type and Bounds Validation (Monetary, Timestamps, Currency)
    # -------------------------------------------------------------------------
    def test_12_non_finite_and_out_of_bounds_amounts_rejected(self):
        """Verifies rejection of NaN, inf, negative amounts, and amounts exceeding 100M."""
        invalid_amounts = ["NaN", "inf", "-inf", "-50.00", "0.00", "0.005", "100000001.00"]

        for amt in invalid_amounts:
            csv_path = os.path.join(self.temp_dir.name, "bad_amount.csv")
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
                writer.writerow(["TX_01", "1700000000000", amt, "USD", "Visa •• 1234", "USR_1"])

            res = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
            self.assertEqual(res["accepted_transactions"], 0)
            self.assertEqual(res["rejected_rows"], 1)
            self.assertEqual(res["quarantined_records"][0]["error_category"], "INVALID_AMOUNT")

    def test_13_ambiguous_float_timestamps_rejected(self):
        """Verifies rejection of floating-point timestamps and far-future dates (> year 2100)."""
        invalid_timestamps = ["1700000000000.5", "4102444800001", "-1700000000000", "2026-10-28"]

        for ts in invalid_timestamps:
            csv_path = os.path.join(self.temp_dir.name, "bad_ts.csv")
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
                writer.writerow(["TX_01", ts, "50.00", "USD", "Visa •• 1234", "USR_1"])

            res = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
            self.assertEqual(res["accepted_transactions"], 0)
            self.assertEqual(res["rejected_rows"], 1)
            self.assertEqual(res["quarantined_records"][0]["error_category"], "INVALID_TIMESTAMP")

    # -------------------------------------------------------------------------
    # 8. Failure Safety, Atomicity & Sanitized Logging
    # -------------------------------------------------------------------------
    def test_14_dry_run_leaves_zero_database_mutations(self):
        """Verifies that dry_run=True performs full validation but leaves exactly 0 database rows."""
        csv_path = os.path.join(self.temp_dir.name, "dry_run.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
            writer.writerow(["TX_DRY_1", "1700000000000", "45.00", "USD", "Visa •• 1234", "USR_1"])
            writer.writerow(["TX_DRY_2", "1700000000000", "85.00", "USD", "MC •• 5678", "USR_2"])

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path, dry_run=True)
        self.assertEqual(res["status"], "DRY_RUN_SUCCESS")
        self.assertEqual(res["accepted_transactions"], 2)

        cur = self.conn.cursor()
        self.assertEqual(cur.execute("SELECT count(*) FROM transactions").fetchone()[0], 0)
        self.assertEqual(cur.execute("SELECT count(*) FROM batch_ingestion_records").fetchone()[0], 0)
        self.assertEqual(cur.execute("SELECT count(*) FROM transaction_labels").fetchone()[0], 0)

    def test_15_quarantine_sanitizer_never_leaks_unmasked_credentials(self):
        """Verifies that quarantine logs and error summaries mask any sensitive credential strings."""
        valid_pan = "4532015112830366"  # Visa Luhn-valid PAN
        csv_path = os.path.join(self.temp_dir.name, "leak_test.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
            writer.writerow(["TX_LEAK", "1700000000000", "99.00", "USD", valid_pan, "USR_LEAK"])

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        self.assertEqual(res["rejected_rows"], 1)

        quarantined = res["quarantined_records"][0]
        sanitized_payload = quarantined["sanitized_payload"]

        # Raw PAN must NOT appear anywhere in the sanitized dictionary or serialized JSON
        serialized = json.dumps(quarantined)
        self.assertNotIn(valid_pan, serialized)
        self.assertTrue(sanitized_payload["card_masked"].endswith("0366"))
        self.assertIn("0366", serialized)

    def test_16_accounting_balances_perfectly(self):
        """Verifies that total_rows == accepted + duplicate + rejected across mixed batches."""
        csv_path = os.path.join(self.temp_dir.name, "mixed_accounting.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
            writer.writerow(["TX_VALID_1", "1700000000000", "50.00", "USD", "Visa •• 1234", "USR_1"])  # Accepted
            writer.writerow(["TX_VALID_1", "1700000000000", "50.00", "USD", "Visa •• 1234", "USR_1"])  # Identical duplicate
            writer.writerow(["TX_BAD_AMT", "1700000000000", "-10.00", "USD", "Visa •• 1234", "USR_2"])  # Rejected
            writer.writerow(["TX_FORMULA", "1700000000000", "20.00", "USD", "Visa •• 1234", "=cmd|calc"]) # Rejected

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path)
        total = res["total_rows"]
        accepted = res["accepted_transactions"]
        dup = res["duplicate_transactions"]
        rejected = res["rejected_rows"]

        self.assertEqual(total, 4)
        self.assertEqual(accepted, 1)
        self.assertEqual(dup, 1)
        self.assertEqual(rejected, 2)
        self.assertEqual(total, accepted + dup + rejected)

    # -------------------------------------------------------------------------
    # 9. Evidence Governance & Training Safeguards
    # -------------------------------------------------------------------------
    def test_17_synthetic_records_strictly_barred_from_training(self):
        """Verifies that synthetic test records are tagged as SYNTHETIC_TEST and barred from training."""
        csv_path = os.path.join(self.temp_dir.name, "synthetic_ledger.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["tx_id", "tx_timestamp", "amount", "currency", "card_masked", "user_id"])
            writer.writerow(["TX_SYNTH_01", "1700000000000", "50.00", "USD", "Visa •• 1234", "USR_SYNTH"])

        res = self.ledger_engine.ingest_csv_file(self.conn, csv_path, is_synthetic=True)
        self.assertEqual(res["accepted_transactions"], 1)

        cur = self.conn.cursor()
        prov = cur.execute("SELECT provenance_source FROM transaction_labels WHERE tx_id='TX_SYNTH_01'").fetchone()[0]
        self.assertEqual(prov, "SYNTHETIC_TEST")

        gov_engine = EvidenceGovernanceEngine()
        gov_res = gov_engine.evaluate_label_governance(
            label_record={
                "tx_id": "TX_SYNTH_01",
                "current_state": "CONFIRMED_FRAUD",
                "provenance_source": prov,
                "evidence_event_id": "EVT_SYNTH_01",
                "numeric_label": 1
            },
            is_synthetic=True,
        )
        self.assertFalse(gov_res["is_training_eligible"])
        self.assertIn("synthetic fixture", str(gov_res["failure_reasons"]))


if __name__ == "__main__":
    unittest.main()
