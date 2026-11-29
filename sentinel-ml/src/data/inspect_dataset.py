"""
SENTINEL AI ML — Safe Dataset Inspection Utility
Inspects raw IEEE-CIS dataset files, validates schemas, verifies join integrity,
and generates reproducible summary telemetry without exposing row-level data.
"""

import os
import sys
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("DatasetInspector")

EXPECTED_FILES = {
    "train_transaction": "train_transaction.csv",
    "train_identity": "train_identity.csv",
    "test_transaction": "test_transaction.csv",
    "test_identity": "test_identity.csv",
}

KEY_COLUMN = "TransactionID"
TARGET_COLUMN = "isFraud"
TIME_COLUMN = "TransactionDT"


def inspect_dataset(data_dir: Path, output_report: Optional[Path] = None) -> Dict[str, Any]:
    """
    Scans the data directory, inspects available CSV files, computes summary statistics,
    and returns a structured report dictionary.
    """
    logger.info("Scanning dataset directory: %s", data_dir)
    report: Dict[str, Any] = {
        "dataset_directory": str(data_dir),
        "files_status": {},
        "all_files_present": False,
        "train_transaction_summary": None,
        "train_identity_summary": None,
        "join_coverage": None,
        "schema_validation": {
            "valid": True,
            "issues": []
        }
    }

    # 1. Check File Presence
    missing_files = []
    for key, filename in EXPECTED_FILES.items():
        filepath = data_dir / filename
        exists = filepath.exists()
        size_bytes = filepath.stat().st_size if exists else 0
        report["files_status"][key] = {
            "filename": filename,
            "present": exists,
            "size_bytes": size_bytes,
            "size_mb": round(size_bytes / (1024 * 1024), 2) if exists else 0
        }
        if not exists:
            missing_files.append(filename)

    if missing_files:
        logger.warning("Missing dataset files in %s: %s", data_dir, missing_files)
        report["all_files_present"] = False
        report["schema_validation"]["issues"].append(
            f"Expected files not found: {missing_files}. Please download IEEE-CIS dataset into {data_dir}."
        )
        if output_report:
            _save_report(report, output_report)
        return report

    report["all_files_present"] = True

    try:
        import pandas as pd
    except ImportError:
        logger.error("pandas is required for deep dataset inspection.")
        report["schema_validation"]["valid"] = False
        report["schema_validation"]["issues"].append("pandas library is not installed in the environment.")
        if output_report:
            _save_report(report, output_report)
        return report

    # 2. Inspect train_transaction.csv
    train_tx_path = data_dir / EXPECTED_FILES["train_transaction"]
    logger.info("Reading %s for structural telemetry...", train_tx_path.name)
    train_tx_df = pd.read_csv(train_tx_path)

    tx_rows, tx_cols = train_tx_df.shape
    tx_unique_ids = train_tx_df[KEY_COLUMN].nunique() if KEY_COLUMN in train_tx_df.columns else 0
    duplicate_tx_ids = tx_rows - tx_unique_ids

    # TransactionDT Range
    time_min = int(train_tx_df[TIME_COLUMN].min()) if TIME_COLUMN in train_tx_df.columns else None
    time_max = int(train_tx_df[TIME_COLUMN].max()) if TIME_COLUMN in train_tx_df.columns else None
    time_span_days = round((time_max - time_min) / 86400, 2) if (time_min is not None and time_max is not None) else None

    # Target Distribution
    target_summary = {}
    if TARGET_COLUMN in train_tx_df.columns:
        counts = train_tx_df[TARGET_COLUMN].value_counts(dropna=False).to_dict()
        total_valid = train_tx_df[TARGET_COLUMN].dropna().count()
        fraud_count = counts.get(1, counts.get(1.0, 0))
        legit_count = counts.get(0, counts.get(0.0, 0))
        fraud_pct = (fraud_count / total_valid * 100.0) if total_valid > 0 else 0.0
        imbalance_ratio = (legit_count / fraud_count) if fraud_count > 0 else 0.0

        target_summary = {
            "column": TARGET_COLUMN,
            "counts": {str(k): int(v) for k, v in counts.items()},
            "fraud_count": int(fraud_count),
            "legit_count": int(legit_count),
            "fraud_rate_pct": round(fraud_pct, 4),
            "imbalance_ratio_neg_to_pos": round(imbalance_ratio, 2)
        }

        # Check for unexpected target values
        unexpected_targets = [v for v in counts.keys() if v not in (0, 1, 0.0, 1.0)]
        if unexpected_targets:
            report["schema_validation"]["issues"].append(
                f"Unexpected target values found in {TARGET_COLUMN}: {unexpected_targets}"
            )
            report["schema_validation"]["valid"] = False
    else:
        report["schema_validation"]["issues"].append(f"Target column '{TARGET_COLUMN}' missing from train transactions.")
        report["schema_validation"]["valid"] = False

    # Missing Values Overview
    tx_missing_series = train_tx_df.isnull().sum()
    tx_cols_with_missing = int((tx_missing_series > 0).sum())
    tx_total_missing_cells = int(tx_missing_series.sum())
    tx_missing_pct = round(tx_total_missing_cells / (tx_rows * tx_cols) * 100.0, 2) if (tx_rows * tx_cols) > 0 else 0.0
    high_missing_cols = int((tx_missing_series / tx_rows > 0.5).sum())

    report["train_transaction_summary"] = {
        "row_count": int(tx_rows),
        "column_count": int(tx_cols),
        "duplicate_keys": int(duplicate_tx_ids),
        "has_timestamp_column": TIME_COLUMN in train_tx_df.columns,
        "transaction_dt_min": time_min,
        "transaction_dt_max": time_max,
        "transaction_dt_span_days": time_span_days,
        "cols_with_missing_values": tx_cols_with_missing,
        "total_missing_cells_pct": tx_missing_pct,
        "columns_with_gt_50pct_missing": high_missing_cols,
        "target_distribution": target_summary
    }

    # 3. Inspect train_identity.csv
    train_id_path = data_dir / EXPECTED_FILES["train_identity"]
    logger.info("Reading %s for identity linkage...", train_id_path.name)
    train_id_df = pd.read_csv(train_id_path)
    id_rows, id_cols = train_id_df.shape
    id_unique_ids = train_id_df[KEY_COLUMN].nunique() if KEY_COLUMN in train_id_df.columns else 0
    id_missing_series = train_id_df.isnull().sum()
    id_missing_pct = round(int(id_missing_series.sum()) / (id_rows * id_cols) * 100.0, 2) if (id_rows * id_cols) > 0 else 0.0

    report["train_identity_summary"] = {
        "row_count": int(id_rows),
        "column_count": int(id_cols),
        "duplicate_keys": int(id_rows - id_unique_ids),
        "cols_with_missing_values": int((id_missing_series > 0).sum()),
        "total_missing_cells_pct": id_missing_pct
    }

    # 4. Join Coverage
    if KEY_COLUMN in train_tx_df.columns and KEY_COLUMN in train_id_df.columns:
        matched_keys = train_tx_df[KEY_COLUMN].isin(train_id_df[KEY_COLUMN]).sum()
        coverage_pct = (matched_keys / tx_rows * 100.0) if tx_rows > 0 else 0.0
        report["join_coverage"] = {
            "transactions_with_identity": int(matched_keys),
            "transactions_without_identity": int(tx_rows - matched_keys),
            "coverage_pct": round(coverage_pct, 2)
        }
        logger.info("Train join coverage: %d / %d transactions (%.2f%%) have identity records.", matched_keys, tx_rows, coverage_pct)

    # 5. Inspect test_transaction.csv
    test_tx_path = data_dir / EXPECTED_FILES["test_transaction"]
    logger.info("Reading %s for test structural telemetry...", test_tx_path.name)
    test_tx_df = pd.read_csv(test_tx_path)
    test_tx_rows, test_tx_cols = test_tx_df.shape
    test_tx_unique_ids = test_tx_df[KEY_COLUMN].nunique() if KEY_COLUMN in test_tx_df.columns else 0
    test_has_fraud_label = TARGET_COLUMN in test_tx_df.columns
    test_time_min = int(test_tx_df[TIME_COLUMN].min()) if TIME_COLUMN in test_tx_df.columns else None
    test_time_max = int(test_tx_df[TIME_COLUMN].max()) if TIME_COLUMN in test_tx_df.columns else None
    test_missing_series = test_tx_df.isnull().sum()
    test_missing_pct = round(int(test_missing_series.sum()) / (test_tx_rows * test_tx_cols) * 100.0, 2) if (test_tx_rows * test_tx_cols) > 0 else 0.0

    report["test_transaction_summary"] = {
        "row_count": int(test_tx_rows),
        "column_count": int(test_tx_cols),
        "duplicate_keys": int(test_tx_rows - test_tx_unique_ids),
        "has_target_label": test_has_fraud_label,
        "transaction_dt_min": test_time_min,
        "transaction_dt_max": test_time_max,
        "cols_with_missing_values": int((test_missing_series > 0).sum()),
        "total_missing_cells_pct": test_missing_pct
    }
    report["test_transaction_has_labels"] = test_has_fraud_label

    # 6. Inspect test_identity.csv
    test_id_path = data_dir / EXPECTED_FILES["test_identity"]
    logger.info("Reading %s for test identity linkage...", test_id_path.name)
    test_id_df = pd.read_csv(test_id_path)
    test_id_rows, test_id_cols = test_id_df.shape
    test_id_unique_ids = test_id_df[KEY_COLUMN].nunique() if KEY_COLUMN in test_id_df.columns else 0
    test_id_missing = test_id_df.isnull().sum()
    test_id_missing_pct = round(int(test_id_missing.sum()) / (test_id_rows * test_id_cols) * 100.0, 2) if (test_id_rows * test_id_cols) > 0 else 0.0

    report["test_identity_summary"] = {
        "row_count": int(test_id_rows),
        "column_count": int(test_id_cols),
        "duplicate_keys": int(test_id_rows - test_id_unique_ids),
        "cols_with_missing_values": int((test_id_missing > 0).sum()),
        "total_missing_cells_pct": test_id_missing_pct
    }

    if KEY_COLUMN in test_tx_df.columns and KEY_COLUMN in test_id_df.columns:
        test_matched = test_tx_df[KEY_COLUMN].isin(test_id_df[KEY_COLUMN]).sum()
        test_cov_pct = (test_matched / test_tx_rows * 100.0) if test_tx_rows > 0 else 0.0
        report["test_join_coverage"] = {
            "transactions_with_identity": int(test_matched),
            "transactions_without_identity": int(test_tx_rows - test_matched),
            "coverage_pct": round(test_cov_pct, 2)
        }
        logger.info("Test join coverage: %d / %d transactions (%.2f%%) have identity records.", test_matched, test_tx_rows, test_cov_pct)

    logger.info("Dataset inspection completed successfully.")
    if output_report:
        _save_report(report, output_report)

    return report


def _save_report(report: Dict[str, Any], output_path: Path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    logger.info("Saved inspection report to %s", output_path)


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent.parent.parent
    
    # Support CLI argument, default to data/, fallback to data/raw/
    if len(sys.argv) > 1:
        data_dir = Path(sys.argv[1]).resolve()
    else:
        candidate_data = base_dir / "data"
        candidate_raw = base_dir / "data" / "raw"
        if (candidate_data / EXPECTED_FILES["train_transaction"]).exists():
            data_dir = candidate_data
        elif (candidate_raw / EXPECTED_FILES["train_transaction"]).exists():
            data_dir = candidate_raw
        else:
            data_dir = candidate_data

    report_file = base_dir / "artifacts" / "dataset_inspection_report.json"

    res = inspect_dataset(data_dir, report_file)
    print("\n================ DATASET INSPECTION SUMMARY ================")
    print(f"Data Directory: {res['dataset_directory']}")
    print(f"All Files Present: {res['all_files_present']}")
    for k, v in res["files_status"].items():
        status = "FOUND" if v["present"] else "MISSING"
        print(f" - {v['filename']}: {status} ({v['size_mb']} MB)")
    print(f"Schema Status: {'VALID' if res['schema_validation']['valid'] else 'INVALID / PENDING'}")

    if res.get("train_transaction_summary"):
        tx = res["train_transaction_summary"]
        print(f"\n[train_transaction.csv]")
        print(f" - Rows: {tx['row_count']:,} | Columns: {tx['column_count']}")
        print(f" - Duplicate IDs: {tx['duplicate_keys']}")
        print(f" - TransactionDT Range: {tx['transaction_dt_min']:,} to {tx['transaction_dt_max']:,} (~{tx['transaction_dt_span_days']} days)")
        print(f" - Total Missing Cells: {tx['total_missing_cells_pct']}% | Cols with >50% Missing: {tx['columns_with_gt_50pct_missing']}")
        tgt = tx["target_distribution"]
        print(f" - Target ({tgt['column']}): {tgt['legit_count']:,} Legit vs {tgt['fraud_count']:,} Fraud ({tgt['fraud_rate_pct']}% fraud)")
        print(f" - Imbalance Ratio: {tgt['imbalance_ratio_neg_to_pos']}:1")

    if res.get("train_identity_summary"):
        ti = res["train_identity_summary"]
        print(f"\n[train_identity.csv]")
        print(f" - Rows: {ti['row_count']:,} | Columns: {ti['column_count']}")
        print(f" - Duplicate IDs: {ti['duplicate_keys']}")

    if res.get("join_coverage"):
        jc = res["join_coverage"]
        print(f" - Train Identity Join Coverage: {jc['transactions_with_identity']:,} ({jc['coverage_pct']}%)")

    if res.get("test_transaction_summary"):
        tt = res["test_transaction_summary"]
        print(f"\n[test_transaction.csv]")
        print(f" - Rows: {tt['row_count']:,} | Columns: {tt['column_count']}")
        print(f" - Duplicate IDs: {tt['duplicate_keys']}")
        print(f" - TransactionDT Range: {tt['transaction_dt_min']:,} to {tt['transaction_dt_max']:,}")
        print(f" - Has Fraud Label: {tt['has_target_label']}")

    if res.get("test_identity_summary"):
        tei = res["test_identity_summary"]
        print(f"\n[test_identity.csv]")
        print(f" - Rows: {tei['row_count']:,} | Columns: {tei['column_count']}")
        print(f" - Duplicate IDs: {tei['duplicate_keys']}")

    if res.get("test_join_coverage"):
        tjc = res["test_join_coverage"]
        print(f" - Test Identity Join Coverage: {tjc['transactions_with_identity']:,} ({tjc['coverage_pct']}%)")

    if res["schema_validation"]["issues"]:
        print("\nIssues / Notes:")
        for issue in res["schema_validation"]["issues"]:
            print(f"   * {issue}")
    print("============================================================\n")

