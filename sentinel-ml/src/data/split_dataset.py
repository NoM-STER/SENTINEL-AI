"""
SENTINEL AI ML — Chronological Dataset Splitting Utility
Performs strict chronological splitting of transaction data based on TransactionDT
to prevent lookahead leakage in fraud detection modeling.
"""

import sys
import json
import logging
from pathlib import Path
from typing import Dict, Any, Tuple, Optional
import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("DatasetSplitter")

TIME_COLUMN = "TransactionDT"
ID_COLUMN = "TransactionID"
TARGET_COLUMN = "isFraud"


def compute_chronological_split(
    df: pd.DataFrame,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    time_col: str = TIME_COLUMN,
    id_col: str = ID_COLUMN,
    target_col: str = TARGET_COLUMN,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
    """
    Sorts transactions chronologically by [time_col, id_col] and partitions into
    Train (train_ratio), Validation (val_ratio), and Test (test_ratio).

    Returns:
        (train_df, val_df, test_df, split_metadata)
    """
    if not (0.999 <= (train_ratio + val_ratio + test_ratio) <= 1.001):
        raise ValueError(f"Split ratios must sum to 1.0, got: {train_ratio + val_ratio + test_ratio}")

    if time_col not in df.columns:
        raise ValueError(f"Temporal column '{time_col}' missing from dataframe.")

    # Sort deterministically
    sort_cols = [time_col]
    if id_col in df.columns:
        sort_cols.append(id_col)

    sorted_df = df.sort_values(by=sort_cols).reset_index(drop=True)
    total_rows = len(sorted_df)

    n_train = int(total_rows * train_ratio)
    n_val = int(total_rows * val_ratio)
    n_test = total_rows - n_train - n_val

    train_df = sorted_df.iloc[:n_train].copy()
    val_df = sorted_df.iloc[n_train:n_train + n_val].copy()
    test_df = sorted_df.iloc[n_train + n_val:].copy()

    # Generate metadata telemetry
    metadata = {
        "total_rows": total_rows,
        "split_ratios": {
            "train": train_ratio,
            "validation": val_ratio,
            "test": test_ratio,
        },
        "partitions": {
            "train": _partition_stats(train_df, time_col, target_col),
            "validation": _partition_stats(val_df, time_col, target_col),
            "test": _partition_stats(test_df, time_col, target_col),
        },
        "boundary_checks": {
            "train_val_gap_seconds": int(val_df[time_col].min() - train_df[time_col].max()) if len(val_df) and len(train_df) else None,
            "val_test_gap_seconds": int(test_df[time_col].min() - val_df[time_col].max()) if len(test_df) and len(val_df) else None,
            "has_lookahead_overlap": bool(
                (train_df[time_col].max() > val_df[time_col].min()) or
                (val_df[time_col].max() > test_df[time_col].min())
            ) if (len(train_df) and len(val_df) and len(test_df)) else False
        }
    }

    return train_df, val_df, test_df, metadata


def _partition_stats(df: pd.DataFrame, time_col: str, target_col: str) -> Dict[str, Any]:
    stats: Dict[str, Any] = {
        "row_count": len(df),
        "dt_min": int(df[time_col].min()) if len(df) and time_col in df.columns else None,
        "dt_max": int(df[time_col].max()) if len(df) and time_col in df.columns else None,
    }
    if stats["dt_min"] is not None and stats["dt_max"] is not None:
        stats["dt_span_days"] = round((stats["dt_max"] - stats["dt_min"]) / 86400, 2)

    if target_col in df.columns:
        fraud_count = int(df[target_col].sum())
        total_valid = int(df[target_col].count())
        legit_count = total_valid - fraud_count
        fraud_rate = (fraud_count / total_valid * 100.0) if total_valid > 0 else 0.0
        stats["target_summary"] = {
            "legit_count": legit_count,
            "fraud_count": fraud_count,
            "fraud_rate_pct": round(fraud_rate, 4),
            "imbalance_ratio": round(legit_count / fraud_count, 2) if fraud_count > 0 else None
        }

    return stats


def run_split_and_save_summary(data_path: Path, output_json: Path) -> Dict[str, Any]:
    """Reads train transactions, computes chronological split, and writes report."""
    logger.info("Loading transactions from %s ...", data_path)
    # We read key columns for computing split and validating
    df = pd.read_csv(data_path)
    logger.info("Computing chronological split across %d rows...", len(df))
    _, _, _, metadata = compute_chronological_split(df)

    output_json.parent.mkdir(parents=True, exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    logger.info("Saved chronological split report to %s", output_json)
    return metadata


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent.parent.parent
    train_tx_file = base_dir / "data" / "train_transaction.csv"
    if not train_tx_file.exists():
        train_tx_file = base_dir / "data" / "raw" / "train_transaction.csv"

    out_file = base_dir / "artifacts" / "chronological_split_summary.json"

    meta = run_split_and_save_summary(train_tx_file, out_file)

    print("\n================ CHRONOLOGICAL SPLIT SUMMARY ================")
    print(f"Total Transactions: {meta['total_rows']:,}")
    for part_name, part in meta["partitions"].items():
        print(f"\n[{part_name.upper()} PARTITION]")
        print(f" - Rows: {part['row_count']:,} ({part['row_count']/meta['total_rows']*100:.2f}%)")
        print(f" - Time Range (DT): {part['dt_min']:,} -> {part['dt_max']:,} (~{part.get('dt_span_days', 0)} days)")
        if "target_summary" in part:
            ts = part["target_summary"]
            print(f" - Target: {ts['legit_count']:,} Legit vs {ts['fraud_count']:,} Fraud ({ts['fraud_rate_pct']}% fraud)")
            print(f" - Imbalance Ratio: {ts['imbalance_ratio']}:1")

    print("\n[TEMPORAL BOUNDARY VERIFICATION]")
    b = meta["boundary_checks"]
    print(f" - Train -> Val Gap: {b['train_val_gap_seconds']} seconds")
    print(f" - Val -> Test Gap: {b['val_test_gap_seconds']} seconds")
    print(f" - Temporal Overlap / Leakage: {b['has_lookahead_overlap']}")
    print("==============================================================\n")
