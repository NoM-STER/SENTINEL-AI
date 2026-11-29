"""
SENTINEL AI ML — Versioned Dataset Exporter & Quality Gatekeeper (Phase 9)
Implements Phase 8 approved export protocol:
- Exports to Apache Parquet with Snappy compression using PyArrow.
- Strictly filters for matured, eligible labels (CONFIRMED_FRAUD -> 1, CONFIRMED_LEGITIMATE -> 0).
- Quarantines UNMATURED, MATURING, DISPUTED_PENDING, and UNRESOLVED records.
- Extracts point-in-time Sentinel-Native 9-feature vectors with zero future lookahead.
- Strips all PII and post-outcome fields (verdict, risk_score, analyst_status).
- Generates cryptographic dataset manifest with row counts, checksums, and version metadata.
"""

import os
import json
import hashlib
import sqlite3
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src.features.native_features import (
    NATIVE_FEATURE_NAMES,
    NativeFeatureExtractor,
)


EXPORT_METADATA_FIELDS = [
    "tx_id_pseudonym",
    "tx_timestamp_ms",
    "label_state",
    "label_provenance_source",
    "sample_weight",
    "target_label",
]

EXPORT_COLUMNS = EXPORT_METADATA_FIELDS + NATIVE_FEATURE_NAMES


def pseudonymize_identifier(raw_id: str, salt: str = "SENTINEL_RESEARCH_SALT_2026") -> str:
    """Computes a salted, one-way SHA-256 pseudonym for customer and transaction IDs."""
    hasher = hashlib.sha256()
    hasher.update(f"{salt}_{raw_id}".encode("utf-8"))
    return f"anon_{hasher.hexdigest()[:16]}"


class VersionedDatasetExporter:
    """
    Exports point-in-time native feature datasets for supervised machine learning experiments.
    """

    def __init__(self, export_dir: str = "data/exports"):
        self.export_dir = Path(export_dir)

    def export_dataset(
        self,
        conn: sqlite3.Connection,
        version: str = "v1.0.0",
        train_ratio: float = 0.70,
        val_ratio: float = 0.15,
        test_ratio: float = 0.15,
        min_amount: float = 0.01,
        max_amount: float = 1000000.0,
        require_independent_evidence: bool = False,
    ) -> Dict[str, Any]:
        """
        Extracts matured, eligible records from SQLite, validates pre-flight gates,
        and saves versioned train, validation, and test Parquet partitions.
        If require_independent_evidence=True, excludes uncorroborated legacy analyst clicks.
        """
        cur = conn.cursor()

        # 1. Query only transactions with eligible, matured labels (CONFIRMED_FRAUD, CONFIRMED_LEGITIMATE)
        # Synthetic records and uncorroborated representment reversals are strictly excluded
        evidence_clause = "AND (l.evidence_event_id IS NOT NULL OR l.provenance_source != 'LEGACY_APP_TELEMETRY') AND lower(l.provenance_source) != 'legacy_app_telemetry'" if require_independent_evidence else ""
        query = f"""
            SELECT 
                t.tx_id, t.user_id, t.user_name, t.card_masked, t.amount, t.currency,
                t.tx_timestamp, t.ip_address, t.location, t.device_hash, t.is_vpn_tor,
                l.current_state, l.numeric_label, l.provenance_source,
                l.inverse_probability_weight, l.is_audit_sample
            FROM transactions t
            INNER JOIN transaction_labels l ON t.tx_id = l.tx_id
            WHERE (
                (l.current_state = 'CONFIRMED_FRAUD' AND l.numeric_label = 1)
                OR (l.current_state = 'CONFIRMED_LEGITIMATE' AND l.numeric_label = 0)
                OR (l.current_state = 'DISPUTE_REVERSED' AND l.numeric_label = 0 AND l.provenance_source = 'TWO_SIDED_AUDIT')
            )
              AND l.numeric_label IS NOT NULL
              AND lower(l.provenance_source) NOT IN ('synthetic_test', 'mock_synthetic')
              AND t.amount BETWEEN ? AND ?
              {evidence_clause}
            ORDER BY t.tx_timestamp ASC
        """
        eligible_rows = cur.execute(query, (min_amount, max_amount)).fetchall()

        if len(eligible_rows) == 0:
            return {
                "status": "EMPTY_DATASET",
                "message": "Zero transactions have reached mature eligible ground-truth state with verified evidence.",
                "exported_rows": 0,
            }

        # Query baseline profiles for initial parameters
        profiles_df = pd.read_sql_query("SELECT * FROM user_profiles", conn)
        init_profiles = {
            r["user_id"]: {
                "trustedDeviceHash": r["trusted_device"],
                "primaryLocation": r["primary_location"],
            }
            for _, r in profiles_df.iterrows()
        }

        # 2. Point-in-time chronological state tracking (zero lookahead)
        user_history: Dict[str, Dict[str, Any]] = {}
        records: List[Dict[str, Any]] = []

        for row in eligible_rows:
            (
                tx_id, u_id, u_name, card_str, amt, curr, t_ms,
                ip, loc, dev_hash, vpn_val,
                curr_state, num_label, prov_source, ipw, is_sample
            ) = row

            if u_id not in user_history:
                p_meta = init_profiles.get(u_id, {})
                user_history[u_id] = {
                    "amounts": [],
                    "timestamps": [],
                    "last_loc": p_meta.get("primaryLocation"),
                    "last_ts": None,
                    "trusted_device": p_meta.get("trustedDeviceHash"),
                }

            uh = user_history[u_id]

            # Calculate running mean & std strictly using events before t_ms
            n_prior = len(uh["amounts"])
            if n_prior > 0:
                hist_avg = float(np.mean(uh["amounts"]))
                std_dev = float(np.std(uh["amounts"]))
            else:
                hist_avg = None
                std_dev = None

            prof_ctx = {
                "historicalAverageAmount": hist_avg,
                "standardDeviation": std_dev,
                "transactionCount": n_prior,
                "trustedDeviceHash": uh["trusted_device"],
                "lastSeenLocation": uh["last_loc"],
                "lastSeenTimestamp": uh["last_ts"],
            }

            recent_ts = [t for t in uh["timestamps"] if t >= t_ms - 60000] + [t_ms]

            tx_dict = {
                "amount": float(amt),
                "timestamp": int(t_ms),
                "vpnOrTor": bool(vpn_val),
                "deviceHash": dev_hash,
                "location": loc,
                "cardMasked": card_str,
            }

            # Extract native 9-feature vector
            vec = NativeFeatureExtractor.extract_vector(tx_dict, prof_ctx, recent_ts)
            valid, violations = NativeFeatureExtractor.validate_vector(vec)
            if not valid:
                raise ValueError(f"Schema invariant violation on tx {tx_id}: {violations}")

            # Assemble clean export record
            record = {
                "tx_id_pseudonym": pseudonymize_identifier(tx_id),
                "tx_timestamp_ms": int(t_ms),
                "label_state": curr_state,
                "label_provenance_source": prov_source,
                "sample_weight": float(ipw) if ipw else 1.0,
                "target_label": int(num_label),
            }
            for i, feat_name in enumerate(NATIVE_FEATURE_NAMES):
                record[feat_name] = float(vec[i])

            records.append(record)

            # Update historical state
            uh["amounts"].append(float(amt))
            uh["timestamps"].append(int(t_ms))
            uh["last_loc"] = loc
            uh["last_ts"] = int(t_ms)

        df = pd.DataFrame(records)
        n_total = len(df)

        # 3. Chronological Train / Val / Test Partitioning
        n_train = int(n_total * train_ratio)
        n_val = int(n_total * val_ratio)
        n_test = n_total - n_train - n_val

        df_train = df.iloc[:n_train].copy()
        df_val = df.iloc[n_train:n_train + n_val].copy()
        df_test = df.iloc[n_train + n_val:].copy()

        # 4. Save Versioned Parquet Files
        version_dir = self.export_dir / version
        version_dir.mkdir(parents=True, exist_ok=True)

        train_path = version_dir / "train_partition.parquet"
        val_path = version_dir / "validation_partition.parquet"
        test_path = version_dir / "test_partition.parquet"

        table_train = pa.Table.from_pandas(df_train, preserve_index=False)
        table_val = pa.Table.from_pandas(df_val, preserve_index=False)
        table_test = pa.Table.from_pandas(df_test, preserve_index=False)

        def get_sha256(fpath: Path) -> str:
            h = hashlib.sha256()
            with open(fpath, "rb") as f:
                while c := f.read(65536):
                    h.update(c)
            return h.hexdigest()

        manifest_path = version_dir / "dataset_manifest.json"

        try:
            pq.write_table(table_train, str(train_path), compression="snappy")
            pq.write_table(table_val, str(val_path), compression="snappy")
            pq.write_table(table_test, str(test_path), compression="snappy")

            manifest = {
                "dataset_version": version,
                "export_timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "format": "parquet",
                "compression": "snappy",
                "feature_schema": "configs/native_feature_schema.yaml",
                "features": NATIVE_FEATURE_NAMES,
                "total_records": n_total,
                "partitions": {
                    "train": {
                        "count": len(df_train),
                        "frauds": int(df_train["target_label"].sum()) if "target_label" in df_train else 0,
                        "legitimate": int((df_train["target_label"] == 0).sum()) if "target_label" in df_train else 0,
                        "sha256": get_sha256(train_path),
                    },
                    "validation": {
                        "count": len(df_val),
                        "frauds": int(df_val["target_label"].sum()) if "target_label" in df_val else 0,
                        "legitimate": int((df_val["target_label"] == 0).sum()) if "target_label" in df_val else 0,
                        "sha256": get_sha256(val_path),
                    },
                    "test": {
                        "count": len(df_test),
                        "frauds": int(df_test["target_label"].sum()) if "target_label" in df_test else 0,
                        "legitimate": int((df_test["target_label"] == 0).sum()) if "target_label" in df_test else 0,
                        "sha256": get_sha256(test_path),
                    },
                },
            }

            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)
        except Exception as e:
            for p in (train_path, val_path, test_path, manifest_path):
                if p.exists():
                    p.unlink()
            raise RuntimeError(f"Export write failed: {str(e)}") from e

        return {
            "status": "SUCCESS",
            "version": version,
            "export_dir": str(version_dir),
            "manifest_file": str(manifest_path),
            "total_records": n_total,
            "partition_counts": {
                "train": len(df_train),
                "validation": len(df_val),
                "test": len(df_test),
            },
        }
