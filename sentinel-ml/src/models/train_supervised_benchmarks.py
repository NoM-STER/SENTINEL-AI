"""
SENTINEL AI ML — Supervised Benchmark Comparison Pipeline (Phase 10)
Trains and compares:
1. Historical Baseline: XGBoost (pre-trained artifact from Phase 2)
2. Regularized Logistic Regression (with SimpleImputer & StandardScaler fit strictly on train)
3. LightGBM (Histogram Gradient Boosting with early stopping on validation)

Enforces strict evaluation discipline:
- Identical chronological 70/15/15 split
- Preprocessing fit strictly on training partition
- Operating thresholds tuned strictly on validation partition
- Held-out test evaluated exactly once with frozen thresholds
- Metrics evaluated at multiple operational alert budgets (1%, 2%, 5%)
- Calibration (Brier score) and single-sample inference latency benchmarked
"""

import os
import sys
import time
import json
import hashlib
import logging
from pathlib import Path
from typing import Dict, Any, Tuple, Optional, List

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd
import yaml
import joblib
from sklearn.linear_model import LogisticRegression
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import brier_score_loss
import xgboost as xgb
import lightgbm as lgb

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
from src.evaluation.unified_evaluation import (
    benchmark_inference_latency,
    _compute_distribution,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("SupervisedBenchmarks")


def compute_alert_budget_metrics(
    y_true: np.ndarray,
    y_proba: np.ndarray,
    budgets: List[float] = [0.01, 0.02, 0.05],
) -> Dict[str, Dict[str, float]]:
    """
    Computes Precision, Recall, and FPR when alerting on the top K% highest risk transactions.
    """
    results = {}
    n_total = len(y_proba)
    n_pos = int(np.sum(y_true))
    n_neg = n_total - n_pos

    for b in budgets:
        pct_label = f"alert_budget_{int(b * 100)}pct"
        # Determine score threshold for top b fraction
        cutoff_quantile = 1.0 - b
        threshold = float(np.quantile(y_proba, cutoff_quantile))

        preds = (y_proba >= threshold).astype(int)
        tp = int(np.sum((preds == 1) & (y_true == 1)))
        fp = int(np.sum((preds == 1) & (y_true == 0)))
        flagged = tp + fp

        precision = float(tp / flagged) if flagged > 0 else 0.0
        recall = float(tp / n_pos) if n_pos > 0 else 0.0
        fpr = float(fp / n_neg) if n_neg > 0 else 0.0

        results[pct_label] = {
            "budget_fraction": b,
            "threshold": round(threshold, 5),
            "flagged_count": flagged,
            "flagged_rate": round(flagged / n_total, 4) if n_total > 0 else 0.0,
            "true_positives": tp,
            "false_positives": fp,
            "precision": round(precision, 5),
            "recall": round(recall, 5),
            "false_positive_rate": round(fpr, 5),
        }

    return results


def run_supervised_comparison(config_path: Path) -> Dict[str, Any]:
    """
    Executes the multi-model comparison across XGBoost, Logistic Regression, and LightGBM.
    """
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    bench_cfg = cfg["ieee_cis_supervised_benchmark"]
    data_dir = PROJECT_ROOT / bench_cfg["data"]["raw_dir"]
    tx_file = data_dir / bench_cfg["data"]["tx_file"]
    id_file = data_dir / bench_cfg["data"]["id_file"]

    logger.info("Loading IEEE-CIS dataset from %s ...", data_dir)
    tx_df = pd.read_csv(tx_file)
    id_df = pd.read_csv(id_file) if id_file.exists() else None
    merged_df = merge_transaction_and_identity(tx_df, id_df)

    # 1. Chronological Split
    split_cfg = bench_cfg["data"]["split"]
    train_df, val_df, test_df, split_meta = compute_chronological_split(
        merged_df,
        train_ratio=split_cfg.get("train_ratio", 0.70),
        val_ratio=split_cfg.get("val_ratio", 0.15),
        test_ratio=split_cfg.get("test_ratio", 0.15),
        time_col=bench_cfg["data"]["temporal_column"],
        target_col=bench_cfg["data"]["target_column"],
    )
    logger.info("Split completed: Train=%d, Val=%d, Test=%d", len(train_df), len(val_df), len(test_df))

    # 2. Extract Feature Matrices via Preprocessor
    preprocessor = SentinelPreprocessor(
        target_col=bench_cfg["data"]["target_column"],
        time_col=bench_cfg["data"]["temporal_column"],
        add_time_features=True,
        drop_raw_time_col=True,
    )
    preprocessor.fit(train_df)

    X_train = preprocessor.transform(train_df)
    y_train = preprocessor.extract_target(train_df).values.astype(int)

    X_val = preprocessor.transform(val_df)
    y_val = preprocessor.extract_target(val_df).values.astype(int)

    X_test = preprocessor.transform(test_df)
    y_test = preprocessor.extract_target(test_df).values.astype(int)

    logger.info("Matrices ready: X_train=%s, X_val=%s, X_test=%s", X_train.shape, X_val.shape, X_test.shape)

    comparison_results = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset": "IEEE-CIS Fraud Detection (Separated Research Benchmark)",
        "split_summary": {
            "train_samples": len(train_df),
            "val_samples": len(val_df),
            "test_samples": len(test_df),
            "train_fraud_rate_pct": round(float(y_train.mean() * 100), 4),
            "val_fraud_rate_pct": round(float(y_val.mean() * 100), 4),
            "test_fraud_rate_pct": round(float(y_test.mean() * 100), 4),
            "feature_count": X_train.shape[1],
        },
        "models": {},
    }

    artifacts_dir = PROJECT_ROOT / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    # -----------------------------------------------------------------
    # MODEL 1: Existing Historical XGBoost Baseline
    # -----------------------------------------------------------------
    logger.info("=== Evaluating Model 1: XGBoost Baseline ===")
    xgb_artifact = artifacts_dir / "sentinel_xgboost_baseline.json"
    if not xgb_artifact.exists():
        raise FileNotFoundError(f"Historical XGBoost baseline missing at: {xgb_artifact}")

    xgb_model = xgb.XGBClassifier()
    xgb_model.load_model(str(xgb_artifact))

    val_proba_xgb = xgb_model.predict_proba(X_val)[:, 1]
    test_proba_xgb = xgb_model.predict_proba(X_test)[:, 1]

    # Select threshold on validation set (target FPR <= 1%)
    val_thresh_info_xgb = find_threshold_at_target_fpr(y_val, val_proba_xgb, target_fpr=0.01)
    oper_threshold_xgb = val_thresh_info_xgb["threshold"]

    val_metrics_xgb = compute_comprehensive_metrics(y_val, val_proba_xgb, oper_threshold_xgb, "validation")
    test_metrics_xgb = compute_comprehensive_metrics(y_test, test_proba_xgb, oper_threshold_xgb, "held_out_test")
    test_budgets_xgb = compute_alert_budget_metrics(y_test, test_proba_xgb, bench_cfg["evaluation_budgets"])
    test_brier_xgb = float(brier_score_loss(y_test, test_proba_xgb))

    latency_xgb = benchmark_inference_latency(
        lambda x: xgb_model.predict_proba(x)[:, 1],
        X_test.iloc[:50].values,
        n_warmup=20,
        n_iterations=200,
    )

    comparison_results["models"]["xgboost_baseline"] = {
        "model_type": "Tree-based Gradient Boosting (XGBoost)",
        "source": "Historical Phase 2 Artifact",
        "device": "cuda (RTX 5070)",
        "operating_threshold": round(oper_threshold_xgb, 5),
        "validation_metrics": val_metrics_xgb,
        "test_metrics": test_metrics_xgb,
        "alert_budget_metrics": test_budgets_xgb,
        "brier_score": round(test_brier_xgb, 5),
        "inference_latency": latency_xgb,
        "artifact_file": "sentinel_xgboost_baseline.json",
        "artifact_size_bytes": xgb_artifact.stat().st_size,
    }

    # -----------------------------------------------------------------
    # MODEL 2: Regularized Logistic Regression
    # -----------------------------------------------------------------
    logger.info("=== Training Model 2: Regularized Logistic Regression ===")
    lr_cfg = bench_cfg["models"]["logistic_regression"]
    t0_lr = time.perf_counter()

    # Fit Imputer strictly on train
    logger.info("Fitting SimpleImputer(median) strictly on X_train...")
    imputer = SimpleImputer(strategy=lr_cfg.get("imputer_strategy", "median"))
    X_train_imp = imputer.fit_transform(X_train)
    X_val_imp = imputer.transform(X_val)
    X_test_imp = imputer.transform(X_test)

    # Fit StandardScaler strictly on train
    logger.info("Fitting StandardScaler strictly on imputed X_train...")
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train_imp).astype(np.float32)
    X_val_scaled = scaler.transform(X_val_imp).astype(np.float32)
    X_test_scaled = scaler.transform(X_test_imp).astype(np.float32)

    lr_model = LogisticRegression(
        C=lr_cfg.get("c_penalty", 0.1),
        solver=lr_cfg.get("solver", "lbfgs"),
        max_iter=lr_cfg.get("max_iter", 500),
        class_weight=lr_cfg.get("class_weight", "balanced"),
        random_state=cfg["random_seed"],
    )
    lr_model.fit(X_train_scaled, y_train)
    lr_duration = time.perf_counter() - t0_lr
    logger.info("Logistic Regression fitted in %.2f seconds.", lr_duration)

    val_proba_lr = lr_model.predict_proba(X_val_scaled)[:, 1]
    test_proba_lr = lr_model.predict_proba(X_test_scaled)[:, 1]

    val_thresh_info_lr = find_threshold_at_target_fpr(y_val, val_proba_lr, target_fpr=0.01)
    oper_threshold_lr = val_thresh_info_lr["threshold"]

    val_metrics_lr = compute_comprehensive_metrics(y_val, val_proba_lr, oper_threshold_lr, "validation")
    test_metrics_lr = compute_comprehensive_metrics(y_test, test_proba_lr, oper_threshold_lr, "held_out_test")
    test_budgets_lr = compute_alert_budget_metrics(y_test, test_proba_lr, bench_cfg["evaluation_budgets"])
    test_brier_lr = float(brier_score_loss(y_test, test_proba_lr))

    # Benchmark single-sample inference latency
    latency_lr = benchmark_inference_latency(
        lambda x: lr_model.predict_proba(scaler.transform(x))[:, 1],
        X_test_imp[:50],
        n_warmup=20,
        n_iterations=200,
    )

    # Save Logistic Regression bundle
    lr_bundle_path = artifacts_dir / "sentinel_logistic_regression.joblib"
    joblib.dump({
        "model": lr_model,
        "imputer": imputer,
        "scaler": scaler,
        "feature_names": preprocessor.feature_names_,
        "operating_threshold": oper_threshold_lr,
    }, lr_bundle_path)

    comparison_results["models"]["logistic_regression"] = {
        "model_type": "Regularized Linear (Logistic Regression L2)",
        "source": "Phase 10 Trained Model",
        "device": "cpu",
        "training_duration_seconds": round(lr_duration, 2),
        "operating_threshold": round(oper_threshold_lr, 5),
        "validation_metrics": val_metrics_lr,
        "test_metrics": test_metrics_lr,
        "alert_budget_metrics": test_budgets_lr,
        "brier_score": round(test_brier_lr, 5),
        "inference_latency": latency_lr,
        "artifact_file": "sentinel_logistic_regression.joblib",
        "artifact_size_bytes": lr_bundle_path.stat().st_size,
    }

    # -----------------------------------------------------------------
    # MODEL 3: LightGBM
    # -----------------------------------------------------------------
    logger.info("=== Training Model 3: LightGBM ===")
    lgb_cfg = bench_cfg["models"]["lightgbm"]
    t0_lgb = time.perf_counter()

    lgb_model = lgb.LGBMClassifier(
        objective=lgb_cfg.get("objective", "binary"),
        learning_rate=lgb_cfg.get("learning_rate", 0.05),
        num_leaves=lgb_cfg.get("num_leaves", 63),
        n_estimators=lgb_cfg.get("n_estimators", 1000),
        subsample=lgb_cfg.get("subsample", 0.8),
        colsample_bytree=lgb_cfg.get("colsample_bytree", 0.8),
        random_state=cfg["random_seed"],
        n_jobs=-1,
        verbose=-1,
    )

    callbacks = [
        lgb.early_stopping(stopping_rounds=lgb_cfg.get("early_stopping_rounds", 50), verbose=False)
    ]
    lgb_model.fit(
        X_train,
        y_train,
        eval_set=[(X_val, y_val)],
        eval_metric="average_precision",
        callbacks=callbacks,
    )
    lgb_duration = time.perf_counter() - t0_lgb
    logger.info("LightGBM fitted in %.2f seconds (best iteration: %d).", lgb_duration, lgb_model.best_iteration_)

    val_proba_lgb = lgb_model.predict_proba(X_val)[:, 1]
    test_proba_lgb = lgb_model.predict_proba(X_test)[:, 1]

    val_thresh_info_lgb = find_threshold_at_target_fpr(y_val, val_proba_lgb, target_fpr=0.01)
    oper_threshold_lgb = val_thresh_info_lgb["threshold"]

    val_metrics_lgb = compute_comprehensive_metrics(y_val, val_proba_lgb, oper_threshold_lgb, "validation")
    test_metrics_lgb = compute_comprehensive_metrics(y_test, test_proba_lgb, oper_threshold_lgb, "held_out_test")
    test_budgets_lgb = compute_alert_budget_metrics(y_test, test_proba_lgb, bench_cfg["evaluation_budgets"])
    test_brier_lgb = float(brier_score_loss(y_test, test_proba_lgb))

    latency_lgb = benchmark_inference_latency(
        lambda x: lgb_model.predict_proba(x)[:, 1],
        X_test.iloc[:50].values,
        n_warmup=20,
        n_iterations=200,
    )

    lgb_artifact_path = artifacts_dir / "sentinel_lightgbm.joblib"
    joblib.dump({
        "model": lgb_model,
        "feature_names": preprocessor.feature_names_,
        "best_iteration": lgb_model.best_iteration_,
        "operating_threshold": oper_threshold_lgb,
    }, lgb_artifact_path)

    comparison_results["models"]["lightgbm"] = {
        "model_type": "Tree-based Histogram Gradient Boosting (LightGBM)",
        "source": "Phase 10 Trained Model",
        "device": "cpu (multi-threaded)",
        "best_iteration": lgb_model.best_iteration_,
        "training_duration_seconds": round(lgb_duration, 2),
        "operating_threshold": round(oper_threshold_lgb, 5),
        "validation_metrics": val_metrics_lgb,
        "test_metrics": test_metrics_lgb,
        "alert_budget_metrics": test_budgets_lgb,
        "brier_score": round(test_brier_lgb, 5),
        "inference_latency": latency_lgb,
        "artifact_file": "sentinel_lightgbm.joblib",
        "artifact_size_bytes": lgb_artifact_path.stat().st_size,
    }

    # Save complete JSON comparison report
    out_json = artifacts_dir / "model_comparison_results.json"
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(comparison_results, f, indent=2)
    logger.info("Saved comparison results to %s", out_json)

    return comparison_results


if __name__ == "__main__":
    cfg_file = PROJECT_ROOT / "configs" / "experiment_comparison.yaml"
    res = run_supervised_comparison(cfg_file)
    print("Supervised Comparison Finished Successfully!")
