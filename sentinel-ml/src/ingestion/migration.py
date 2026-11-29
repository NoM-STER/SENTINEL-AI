"""
SENTINEL AI ML — SQLite Schema Migration & Database Safety Engine (Phase 9)
Provides versioned, transactional, and recoverable schema migrations:
- Online verified database backups with integrity checking
- Verified rollback and recovery procedures
- Idempotent schema migrations tracked via PRAGMA user_version
- Full preservation of existing transactions, verdicts, and audit logs
"""

import os
import sys
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Dict, Any, Optional, Tuple


SCHEMA_V1_DDL = """
-- 1. Batch Ingestion Records: Tracks file identity, checksums, and row-level stats
CREATE TABLE IF NOT EXISTS batch_ingestion_records (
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
);

-- 2. Dispute Events: Captures external dispute feeds (e.g. Visa TC40, Mastercard SAFE)
CREATE TABLE IF NOT EXISTS dispute_events (
    event_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_event_id TEXT NOT NULL,
    matched_tx_id TEXT,
    matching_status TEXT NOT NULL, -- EXACT_MATCH, COMPOSITE_MATCH, AMBIGUOUS_MATCH, UNMATCHED
    candidate_tx_ids TEXT,        -- JSON list of candidate IDs if ambiguous
    dispute_amount REAL NOT NULL,
    currency TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    event_timestamp INTEGER NOT NULL,
    ingestion_timestamp INTEGER NOT NULL,
    outcome_status TEXT NOT NULL,   -- CONFIRMED_FRAUD, DISPUTED_PENDING, DISPUTE_REVERSED
    batch_id TEXT REFERENCES batch_ingestion_records(batch_id),
    resolution_metadata TEXT,
    FOREIGN KEY(matched_tx_id) REFERENCES transactions(tx_id),
    UNIQUE(source, source_event_id)
);

CREATE INDEX IF NOT EXISTS idx_dispute_matched_tx ON dispute_events(matched_tx_id);
CREATE INDEX IF NOT EXISTS idx_dispute_matching_status ON dispute_events(matching_status);
CREATE INDEX IF NOT EXISTS idx_dispute_event_ts ON dispute_events(event_timestamp);

-- 3. Label Lifecycle History: Full auditable revision history of ground-truth state changes
CREATE TABLE IF NOT EXISTS label_lifecycle_history (
    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tx_id TEXT NOT NULL,
    previous_state TEXT,
    new_state TEXT NOT NULL,       -- UNMATURED, MATURING, CONFIRMED_LEGITIMATE, DISPUTED_PENDING, CONFIRMED_FRAUD, UNRESOLVED_INSUFFICIENT_EVIDENCE, DISPUTE_REVERSED
    numeric_label INTEGER,         -- 0 (legit), 1 (fraud), or NULL (quarantined/unresolved)
    transition_reason TEXT NOT NULL,
    provenance_source TEXT NOT NULL,
    evidence_event_id TEXT,
    actor TEXT NOT NULL,
    transition_timestamp INTEGER NOT NULL,
    FOREIGN KEY(tx_id) REFERENCES transactions(tx_id),
    FOREIGN KEY(evidence_event_id) REFERENCES dispute_events(event_id)
);

CREATE INDEX IF NOT EXISTS idx_history_tx_id ON label_lifecycle_history(tx_id);
CREATE INDEX IF NOT EXISTS idx_history_transition_ts ON label_lifecycle_history(transition_timestamp);

-- 4. Audit Sampling Records: Tracks stratified random audit sampling on approved traffic
CREATE TABLE IF NOT EXISTS audit_sampling_records (
    sampling_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tx_id TEXT NOT NULL UNIQUE,
    sampling_stratum TEXT NOT NULL, -- LOW_VALUE_APPROVED, HIGH_VALUE_APPROVED, CHALLENGED_ALERT, BLOCKED_ALERT
    configured_probability REAL NOT NULL,
    random_selection_outcome INTEGER NOT NULL, -- 1 = selected for review, 0 = unsampled
    random_draw_value REAL NOT NULL,
    inverse_probability_weight REAL NOT NULL,
    selection_timestamp INTEGER NOT NULL,
    audit_review_status TEXT DEFAULT 'PENDING',
    FOREIGN KEY(tx_id) REFERENCES transactions(tx_id)
);

CREATE INDEX IF NOT EXISTS idx_sampling_outcome ON audit_sampling_records(random_selection_outcome);

-- 5. Current Transaction Labels: High-performance point-in-time state lookup
CREATE TABLE IF NOT EXISTS transaction_labels (
    tx_id TEXT PRIMARY KEY,
    current_state TEXT NOT NULL,
    numeric_label INTEGER,
    provenance_source TEXT NOT NULL,
    evidence_event_id TEXT,
    last_updated_timestamp INTEGER NOT NULL,
    is_audit_sample INTEGER DEFAULT 0,
    inclusion_probability REAL DEFAULT 0.0,
    inverse_probability_weight REAL DEFAULT 1.0,
    FOREIGN KEY(tx_id) REFERENCES transactions(tx_id),
    FOREIGN KEY(evidence_event_id) REFERENCES dispute_events(event_id)
);

CREATE INDEX IF NOT EXISTS idx_labels_state ON transaction_labels(current_state);
CREATE INDEX IF NOT EXISTS idx_labels_numeric ON transaction_labels(numeric_label);
"""


def verify_database_integrity(db_path: str) -> Tuple[bool, str]:
    """Runs SQLite PRAGMA integrity_check to verify database file health."""
    if not os.path.exists(db_path):
        return False, f"Database file does not exist: {db_path}"

    try:
        conn = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
        cur = conn.cursor()
        res = cur.execute("PRAGMA integrity_check").fetchone()
        conn.close()
        if res and res[0] == "ok":
            return True, "Integrity check passed (ok)"
        return False, f"Integrity check failed: {res}"
    except Exception as e:
        return False, f"Integrity check error: {str(e)}"


def backup_database(db_path: str, backup_dir: Optional[str] = None) -> str:
    """
    Creates a verified, recoverable online backup of the database using SQLite's backup API.
    Verifies integrity of the newly created backup file before returning.
    """
    src_path = Path(db_path).resolve()
    if not src_path.exists():
        raise FileNotFoundError(f"Source database not found at: {src_path}")

    target_dir = Path(backup_dir) if backup_dir else src_path.parent / "backups"
    target_dir.mkdir(parents=True, exist_ok=True)

    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    backup_filename = f"{src_path.stem}_backup_{timestamp_str}.db"
    backup_file = target_dir / backup_filename

    # Perform online backup using SQLite backup API for live consistency
    src_conn = sqlite3.connect(src_path)
    dst_conn = sqlite3.connect(backup_file)
    with dst_conn:
        src_conn.backup(dst_conn, pages=100)
    dst_conn.close()
    src_conn.close()

    # Verify backup integrity
    ok, msg = verify_database_integrity(str(backup_file))
    if not ok:
        if backup_file.exists():
            backup_file.unlink()
        raise RuntimeError(f"Database backup verification failed: {msg}")

    return str(backup_file)


def restore_database(backup_path: str, target_db_path: str) -> None:
    """
    Restores target database from a verified backup.
    Verifies both source backup integrity and restored target database integrity.
    """
    src_path = Path(backup_path).resolve()
    dst_path = Path(target_db_path).resolve()

    if not src_path.exists():
        raise FileNotFoundError(f"Backup file not found at: {src_path}")

    ok, msg = verify_database_integrity(str(src_path))
    if not ok:
        raise ValueError(f"Cannot restore from corrupt backup: {msg}")

    # Use atomic file copy with temporary staging to avoid half-written restores
    staging_path = dst_path.with_suffix(".restore_tmp")
    shutil.copy2(src_path, staging_path)

    # Verify staged copy
    ok_stage, msg_stage = verify_database_integrity(str(staging_path))
    if not ok_stage:
        if staging_path.exists():
            staging_path.unlink()
        raise RuntimeError(f"Staged restore failed verification: {msg_stage}")

    # Atomic rename/replace
    if dst_path.exists():
        dst_path.unlink()
    shutil.move(staging_path, dst_path)

    # Final target check
    ok_dst, msg_dst = verify_database_integrity(str(dst_path))
    if not ok_dst:
        raise RuntimeError(f"Restored database failed final integrity check: {msg_dst}")


def get_schema_version(db_path: str) -> int:
    """Retrieves PRAGMA user_version from SQLite database."""
    conn = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
    cur = conn.cursor()
    version = int(cur.execute("PRAGMA user_version").fetchone()[0])
    conn.close()
    return version


def apply_migrations(db_path: str, target_version: int = 1) -> Dict[str, Any]:
    """
    Executes idempotent, transactional schema migrations up to target_version.
    Ensures zero mutation or loss of existing transaction data.
    """
    resolved_path = Path(db_path).resolve()
    if not resolved_path.exists():
        raise FileNotFoundError(f"Database not found: {resolved_path}")

    initial_version = get_schema_version(str(resolved_path))
    if initial_version >= target_version:
        return {
            "status": "NOOP",
            "initial_version": initial_version,
            "current_version": initial_version,
            "migrations_applied": [],
        }

    conn = sqlite3.connect(resolved_path)
    cur = conn.cursor()

    applied = []
    try:
        cur.execute("BEGIN IMMEDIATE")

        if initial_version < 1 and target_version >= 1:
            # 1. Apply Schema V1 DDL
            cur.executescript(SCHEMA_V1_DDL)

            # 2. Seed initial transaction_labels for existing transactions without labels
            cur.execute("""
                INSERT OR IGNORE INTO transaction_labels (
                    tx_id, current_state, numeric_label, provenance_source,
                    evidence_event_id, last_updated_timestamp, is_audit_sample,
                    inclusion_probability, inverse_probability_weight
                )
                SELECT 
                    tx_id,
                    CASE 
                        WHEN analyst_status = 'CONFIRMED_FRAUD' THEN 'CONFIRMED_FRAUD'
                        WHEN analyst_status = 'APPROVED_OVERRIDE' THEN 'CONFIRMED_LEGITIMATE'
                        ELSE 'UNMATURED'
                    END as current_state,
                    CASE 
                        WHEN analyst_status = 'CONFIRMED_FRAUD' THEN 1
                        WHEN analyst_status = 'APPROVED_OVERRIDE' THEN 0
                        ELSE NULL
                    END as numeric_label,
                    'LEGACY_APP_TELEMETRY' as provenance_source,
                    NULL as evidence_event_id,
                    tx_timestamp as last_updated_timestamp,
                    0 as is_audit_sample,
                    0.0 as inclusion_probability,
                    1.0 as inverse_probability_weight
                FROM transactions
            """)

            # 3. Update PRAGMA user_version
            cur.execute("PRAGMA user_version = 1")
            applied.append(1)

        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        raise RuntimeError(f"Migration transaction failed and was rolled back: {str(e)}") from e

    conn.close()

    # Final integrity check after migration
    ok, msg = verify_database_integrity(str(resolved_path))
    if not ok:
        raise RuntimeError(f"Database integrity verification failed post-migration: {msg}")

    final_version = get_schema_version(str(resolved_path))
    return {
        "status": "SUCCESS",
        "initial_version": initial_version,
        "current_version": final_version,
        "migrations_applied": applied,
    }
