"""
SENTINEL AI ML — XGBoost Baseline Training & Operational Evaluation Pipeline
Reproducible, leak-free training pipeline:
- Loads IEEE-CIS dataset from data/
- Merges identity table with transaction table safely
- Partitions chronologically: 70% Train, 15% Validation, 15% Test
- Fits SentinelPreprocessor strictly on the training partition
- Trains XGBoost with GPU acceleration (RTX 5070 / CUDA) and CPU fallback
- Selects operational threshold strictly on the validation partition
- Evaluates held-out test partition exactly once with frozen threshold
- Saves model artifacts, preprocessor state, metadata, and evaluation report
"""

import sys
import time
import json
import logging
from pathlib import Path
import sys

# Ensure project root is in sys.path
project_root = str(Path(__file__).resolve().parent.parent.parent)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from typing import Dict, Any, Tuple, Optional
import numpy as np
import pandas as pd
import yaml
import xgboost as xgb
import sklearn

from src.data.split_dataset import compute_chronological_split
from src.features.preprocessor import (
    SentinelPreprocessor,
    merge_transaction_and_identity,
)
from src.evaluation.metrics import (
    compute_comprehensive_metrics,
    find_threshold_at_target_fpr,
    find_threshold_max_f1,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("TrainXGBoost")


def load_config(config_path: Path) -> Dict[str, Any]:
    """Loads YAML configuration file."""
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def detect_and_test_device(preferred_device: str = "cuda") -> Tuple[str, str]:
    """
    Verifies if preferred device (e.g. 'cuda') is genuinely operational for XGBoost.
    Falls back to 'cpu' if initialization fails.
    Returns (selected_device, status_message).
    """
    if preferred_device.lower() in ("cuda", "gpu"):
        try:
            logger.info("Verifying XGBoost GPU acceleration on device='cuda'...")
            test_x = np.random.randn(20, 5).astype(np.float32)
            test_y = np.array([0, 1] * 10)
            probe = xgb.XGBClassifier(n_estimators=2, max_depth=2, tree_method="hist", device="cuda")
            probe.fit(test_x, test_y)
            logger.info("XGBoost GPU check succeeded! Utilizing device='cuda' (NVIDIA GPU).")
            return "cuda", "NVIDIA CUDA GPU acceleration verified and active"
        except Exception as e:
            logger.warning("GPU initialization failed: %s. Falling back to device='cpu'.", e)
            return "cpu", f"Fallback to CPU due to GPU probe error: {str(e)}"
    return "cpu", "CPU specified by configuration"


def train_and_evaluate(config_path: Path) -> Dict[str, Any]:
    """Runs the end-to-end training and evaluation workflow."""
    start_time = time.perf_counter()
    cfg = load_config(config_path)
    base_dir = config_path.resolve().parent.parent

    data_dir = base_dir / cfg["data"].get("raw_dir", "data")
    tx_file = data_dir / "train_transaction.csv"
    id_file = data_dir / "train_identity.csv"

    if not tx_file.exists():
        raise FileNotFoundError(f"Missing train_transaction.csv at {tx_file}")

    # 1. Load Data
    logger.info("Loading train transactions from %s ...", tx_file)
    tx_df = pd.read_csv(tx_file)
    logger.info("Loaded %d transactions (%d columns).", len(tx_df), len(tx_df.columns))

    id_df = None
    if id_file.exists():
        logger.info("Loading train identity from %s ...", id_file)
        id_df = pd.read_csv(id_file)
        logger.info("Loaded %d identity records (%d columns).", len(id_df), len(id_df.columns))

    # 2. Merge Identity & Transactions
    logger.info("Merging transaction and identity data...")
    merged_df = merge_transaction_and_identity(tx_df, id_df)
    logger.info("Merged dataset shape: %s", merged_df.shape)

    # 3. Chronological Split (70% Train, 15% Val, 15% Test)
    split_cfg = cfg["data"]["split"]
    train_df, val_df, test_df, split_meta = compute_chronological_split(
        merged_df,
        train_ratio=split_cfg.get("train_ratio", 0.70),
        val_ratio=split_cfg.get("val_ratio", 0.15),
        test_ratio=split_cfg.get("test_ratio", 0.15),
        time_col=cfg["data"].get("temporal_column", "TransactionDT"),
        target_col=cfg["data"].get("target_column", "isFraud"),
    )
    logger.info(
        "Chronological splits ready: Train=%d, Val=%d, Test=%d (Total=%d)",
        len(train_df), len(val_df), len(test_df), len(merged_df)
    )

    # 4. Fit Preprocessor strictly on Train Partition
    preprocessor = SentinelPreprocessor(
        target_col=cfg["data"].get("target_column", "isFraud"),
        id_col="TransactionID",
        time_col=cfg["data"].get("temporal_column", "TransactionDT"),
        add_time_features=True,
        drop_raw_time_col=True,
    )
    preprocessor.fit(train_df)

    # Transform partitions
    logger.info("Transforming train, validation, and held-out test partitions...")
    X_train = preprocessor.transform(train_df)
    y_train = preprocessor.extract_target(train_df).values.astype(int)

    X_val = preprocessor.transform(val_df)
    y_val = preprocessor.extract_target(val_df).values.astype(int)

    X_test = preprocessor.transform(test_df)
    y_test = preprocessor.extract_target(test_df).values.astype(int)

    logger.info("Feature matrices: X_train=%s, X_val=%s, X_test=%s", X_train.shape, X_val.shape, X_test.shape)

    # 5. Determine Device Feasibility
    preferred_device = cfg["training"].get("device", "cuda")
    actual_device, device_msg = detect_and_test_device(preferred_device)

    # 6. Train XGBoost Model
    train_params = cfg["training"]["params"]
    seed = cfg["training"].get("seed", 42)

    early_stopping_rounds = train_params.get("early_stopping_rounds", 50)
    eval_metrics = train_params.get("eval_metric", ["aucpr", "auc"])
    if isinstance(eval_metrics, list):
        primary_eval_metric = eval_metrics[0]
    else:
        primary_eval_metric = eval_metrics

    logger.info(
        "Initializing XGBoost with device='%s', tree_method='%s', max_depth=%d, lr=%.3f, n_estimators=%d",
        actual_device, cfg["training"].get("tree_method", "hist"),
        train_params.get("max_depth", 6), train_params.get("learning_rate", 0.05),
        train_params.get("n_estimators", 1000)
    )

    model = xgb.XGBClassifier(
        n_estimators=train_params.get("n_estimators", 1000),
        learning_rate=train_params.get("learning_rate", 0.05),
        max_depth=train_params.get("max_depth", 6),
        subsample=train_params.get("subsample", 0.8),
        colsample_bytree=train_params.get("colsample_bytree", 0.8),
        scale_pos_weight=train_params.get("scale_pos_weight", 1.0),
        tree_method=cfg["training"].get("tree_method", "hist"),
        device=actual_device,
        eval_metric=primary_eval_metric,
        early_stopping_rounds=early_stopping_rounds,
        random_state=seed,
    )

    fit_start = time.perf_counter()
    logger.info("Starting model training with early stopping on validation partition...")
    model.fit(
        X_train,
        y_train,
        eval_set=[(X_val, y_val)],
        verbose=50,
    )
    fit_duration = time.perf_counter() - fit_start
    logger.info("Training completed in %.2f seconds (Best iteration: %d).", fit_duration, model.best_iteration)

    # 7. Predict on Validation for Threshold Tuning
    logger.info("Predicting on validation partition...")
    val_proba = model.predict_proba(X_val)[:, 1]

    # Threshold Selection Strategies (Strictly on Validation Set)
    target_fpr = cfg["evaluation"].get("target_fpr", 0.01)
    fpr_tuning = find_threshold_at_target_fpr(y_val, val_proba, target_fpr=target_fpr)
    f1_tuning = find_threshold_max_f1(y_val, val_proba)

    # We select the operational threshold based on the configured strategy
    operating_strategy = cfg["evaluation"].get("operating_point_strategy", "fixed_fpr")
    if operating_strategy == "fixed_fpr":
        selected_threshold = fpr_tuning["threshold"]
        selected_reason = f"Fixed FPR constraint <= {target_fpr*100:.1f}% on validation"
    else:
        selected_threshold = f1_tuning["threshold"]
        selected_reason = "Maximum F1 score on validation"

    logger.info(
        "Threshold selection on Validation (Strategy: %s): Selected T*=%.5f (Reason: %s)",
        operating_strategy, selected_threshold, selected_reason
    )
    logger.info(
        "Validation at T*=%.5f -> Precision=%.4f, Recall=%.4f, FPR=%.4f, F1=%.4f",
        selected_threshold, fpr_tuning["achieved_precision"], fpr_tuning["achieved_recall"],
        fpr_tuning["achieved_fpr"], fpr_tuning["achieved_f1"]
    )

    # 8. Freeze Threshold and Evaluate All Partitions
    logger.info("Freezing decision threshold and evaluating all partitions...")
    train_proba = model.predict_proba(X_train)[:, 1]
    test_proba = model.predict_proba(X_test)[:, 1]

    train_metrics = compute_comprehensive_metrics(y_train, train_proba, selected_threshold, "train")
    val_metrics = compute_comprehensive_metrics(y_val, val_proba, selected_threshold, "validation")
    test_metrics = compute_comprehensive_metrics(y_test, test_proba, selected_threshold, "held_out_test")

    total_duration = time.perf_counter() - start_time

    # 9. Assemble Artifacts and Metadata
    artifacts_dir = base_dir / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    # Save Model Artifact
    model_artifact_path = artifacts_dir / "sentinel_xgboost_baseline.json"
    model.save_model(model_artifact_path)
    logger.info("Saved trained model to %s", model_artifact_path)

    # Save Preprocessor State
    preprocessor_state_path = artifacts_dir / "preprocessor_state.json"
    preprocessor.save_state(preprocessor_state_path)

    # Save Model Metadata
    metadata = {
        "model_name": cfg.get("model_name", "sentinel_xgboost_fraud_detector"),
        "model_version": cfg.get("version", "1.0.0"),
        "algorithm": "xgboost",
        "xgboost_version": xgb.__version__,
        "scikit_learn_version": sklearn.__version__,
        "device_used": actual_device,
        "device_status": device_msg,
        "feature_count": len(preprocessor.feature_names_),
        "feature_names": preprocessor.feature_names_,
        "categorical_features": preprocessor.categorical_cols_,
        "numerical_features": preprocessor.numeric_cols_,
        "training_time_seconds": round(fit_duration, 2),
        "total_pipeline_time_seconds": round(total_duration, 2),
        "best_iteration": int(model.best_iteration) if hasattr(model, "best_iteration") else None,
        "best_score_aucpr": float(model.best_score) if hasattr(model, "best_score") else None,
        "hyperparameters": {
            "max_depth": train_params.get("max_depth", 6),
            "learning_rate": train_params.get("learning_rate", 0.05),
            "n_estimators": train_params.get("n_estimators", 1000),
            "subsample": train_params.get("subsample", 0.8),
            "colsample_bytree": train_params.get("colsample_bytree", 0.8),
            "early_stopping_rounds": early_stopping_rounds,
            "seed": seed,
        },
        "threshold_selection": {
            "operating_strategy": operating_strategy,
            "selected_threshold": selected_threshold,
            "selection_rationale": selected_reason,
            "validation_fixed_fpr_1pct": fpr_tuning,
            "validation_max_f1": f1_tuning,
        },
        "dataset_split": split_meta,
    }

    metadata_path = artifacts_dir / "model_metadata.json"
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)
    logger.info("Saved model metadata to %s", metadata_path)

    # Save Evaluation Report
    eval_report = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "model_name": cfg.get("model_name", "sentinel_xgboost_fraud_detector"),
        "model_version": cfg.get("version", "1.0.0"),
        "device_used": actual_device,
        "training_duration_seconds": round(fit_duration, 2),
        "operating_threshold": selected_threshold,
        "operating_strategy": operating_strategy,
        "metrics": {
            "train": train_metrics,
            "validation": val_metrics,
            "held_out_test": test_metrics,
        },
        "operational_fpr_1pct_comparison": {
            "validation": fpr_tuning,
            "held_out_test_at_val_threshold": {
                "achieved_fpr": test_metrics["false_positive_rate"],
                "achieved_recall": test_metrics["recall"],
                "achieved_precision": test_metrics["precision"],
                "achieved_f1": test_metrics["f1_score"],
            }
        }
    }

    report_path = artifacts_dir / "evaluation_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(eval_report, f, indent=2)
    logger.info("Saved evaluation report to %s", report_path)

    return eval_report


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent.parent.parent
    config_file = base_dir / "configs" / "baseline_xgboost.yaml"

    report = train_and_evaluate(config_file)

    print("\n================ SENTINEL AI ML — XGBOOST BASELINE REPORT ================")
    print(f"Device Used: {report['device_used'].upper()} | Training Duration: {report['training_duration_seconds']}s")
    print(f"Operational Threshold (Selected on Val): {report['operating_threshold']:.5f} ({report['operating_strategy']})")
    
    for split_key in ["train", "validation", "held_out_test"]:
        m = report["metrics"][split_key]
        print(f"\n[{m['partition'].upper()} PARTITION] (N = {m['sample_count']:,}, Fraud = {m['fraud_count']:,} [{m['fraud_prevalence_pct']}%])")
        print(f" - ROC-AUC: {m['roc_auc']:.5f} | PR-AUC (Average Precision): {m['pr_auc']:.5f}")
        print(f" - Precision: {m['precision']*100:.2f}% | Recall: {m['recall']*100:.2f}% | F1: {m['f1_score']:.4f}")
        print(f" - FPR: {m['false_positive_rate']*100:.3f}% | Specificity: {m['specificity']*100:.2f}%")
        cm = m["confusion_matrix"]
        print(f" - Confusion Matrix: [TN={cm['tn']:,}, FP={cm['fp']:,}, FN={cm['fn']:,}, TP={cm['tp']:,}]")

    print("\n==========================================================================")
