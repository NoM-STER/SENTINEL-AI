"""
SENTINEL AI ML — Safe Database Migration Runner (Phase 9)
Executes verified backup and Schema V1 migration on sentinel_fraud.db.
"""

import sys
import sqlite3
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ingestion.migration import (
    backup_database,
    apply_migrations,
    verify_database_integrity,
    get_schema_version,
)


def main():
    db_path = r"C:\Users\PLAY\.gemini\antigravity\scratch\ai-fraud-detection-java\sentinel_fraud.db"
    print("=== 1. Pre-Migration Audit ===")
    ok, msg = verify_database_integrity(db_path)
    print(f"Pre-migration integrity: {ok} ({msg})")
    v_before = get_schema_version(db_path)
    print(f"PRAGMA user_version before: {v_before}")

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    tx_count_before = cur.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    profile_count_before = cur.execute("SELECT COUNT(*) FROM user_profiles").fetchone()[0]
    audit_count_before = cur.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
    conn.close()

    print(f"Transactions before: {tx_count_before}")
    print(f"User profiles before: {profile_count_before}")
    print(f"Audit logs before: {audit_count_before}")

    print("\n=== 2. Creating Verified Online Backup ===")
    backup_path = backup_database(db_path)
    print(f"Backup successfully verified and saved to: {backup_path}")

    print("\n=== 3. Applying Schema V1 Migrations ===")
    result = apply_migrations(db_path, target_version=1)
    print(f"Migration result: {result}")

    print("\n=== 4. Post-Migration Verification ===")
    ok_post, msg_post = verify_database_integrity(db_path)
    print(f"Post-migration integrity: {ok_post} ({msg_post})")
    v_after = get_schema_version(db_path)
    print(f"PRAGMA user_version after: {v_after}")

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    tx_count_after = cur.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    profile_count_after = cur.execute("SELECT COUNT(*) FROM user_profiles").fetchone()[0]
    audit_count_after = cur.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
    label_count = cur.execute("SELECT COUNT(*) FROM transaction_labels").fetchone()[0]

    tables = [
        "batch_ingestion_records",
        "dispute_events",
        "label_lifecycle_history",
        "audit_sampling_records",
        "transaction_labels",
    ]
    table_status = {}
    for t in tables:
        exists = cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
        table_status[t] = bool(exists)

    # Check breakdown of initial seeded labels
    state_counts = cur.execute("SELECT current_state, COUNT(*) FROM transaction_labels GROUP BY current_state").fetchall()
    conn.close()

    print(f"Transactions after: {tx_count_after} (100% preserved: {tx_count_before == tx_count_after})")
    print(f"User profiles after: {profile_count_after} (100% preserved: {profile_count_before == profile_count_after})")
    print(f"Audit logs after: {audit_count_after} (100% preserved: {audit_count_before == audit_count_after})")
    print(f"Seeded transaction_labels count: {label_count}")
    print(f"Table verification: {table_status}")
    print(f"Label states distribution: {dict(state_counts)}")


if __name__ == "__main__":
    main()
