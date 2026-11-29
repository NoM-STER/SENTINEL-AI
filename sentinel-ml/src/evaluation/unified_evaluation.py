"""
SENTINEL AI ML — Unified Evaluation Framework for Supervised and Anomaly Models
Provides standard, leak-free performance telemetry across model families:
- Supervised metrics (PR-AUC, ROC-AUC, Precision, Recall, F1, Confusion Matrix)
- Unsupervised anomaly score telemetry and empirical contamination quantiles
- Strict label verification guards (marks uncomputable metrics when labels absent)
- Threshold selection guards (prohibits threshold tuning on test/held-out folds)
- Latency and model resource benchmarking
"""

import time
from typing import Dict, Any, Optional, Callable, Union
import numpy as np

from src.evaluation.metrics import (
    compute_comprehensive_metrics,
    find_threshold_at_target_fpr,
    find_threshold_max_f1,
)


def evaluate_supervised(
    y_true: Optional[np.ndarray],
    y_proba: np.ndarray,
    threshold: float,
    partition_name: str = "evaluation",
    is_held_out: bool = False,
) -> Dict[str, Any]:
    """
    Evaluates supervised model predictions against verified ground-truth labels.
    If y_true is None or lacks both classes, records explicit uncomputability notice.
    """
    if y_true is None:
        return {
            "partition": partition_name,
            "has_verified_labels": False,
            "sample_count": len(y_proba),
            "uncomputable_reason": "Ground-truth labels (y_true) are absent. Supervised classification metrics cannot be calculated.",
            "roc_auc": None,
            "pr_auc": None,
            "precision": None,
            "recall": None,
            "f1_score": None,
            "confusion_matrix": None,
            "score_distribution": _compute_distribution(y_proba),
        }

    # Verify both classes exist
    unique_labels = np.unique(y_true)
    if len(unique_labels) < 2:
        return {
            "partition": partition_name,
            "has_verified_labels": False,
            "sample_count": len(y_proba),
            "uncomputable_reason": f"y_true contains only single class {unique_labels.tolist()}. AUC and Precision/Recall are undefined.",
            "roc_auc": None,
            "pr_auc": None,
            "score_distribution": _compute_distribution(y_proba),
        }

    res = compute_comprehensive_metrics(y_true, y_proba, threshold, partition_name)
    res["has_verified_labels"] = True
    res["is_held_out"] = is_held_out
    res["score_distribution"] = _compute_distribution(y_proba)
    return res


def evaluate_unsupervised_anomaly(
    anomaly_scores: np.ndarray,
    threshold: Optional[float] = None,
    target_contamination: float = 0.01,
    partition_name: str = "unlabeled_traffic",
    y_ground_truth: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """
    Evaluates unsupervised anomaly detector outputs:
    - If y_ground_truth is None: Computes score distributions, empirical quantile cutoffs,
      and flagged anomaly counts. Explicitly sets supervised metrics to None.
    - If y_ground_truth is provided (e.g. controlled evaluation benchmark):
      Computes full PR-AUC, ROC-AUC, and confusion matrix using the anomaly score.
    """
    scores = np.asarray(anomaly_scores, dtype=np.float64)
    dist = _compute_distribution(scores)

    # Determine threshold from target contamination if not explicitly specified
    if threshold is None:
        # e.g., 99th percentile threshold for 1% target contamination
        quantile_cutoff = 1.0 - target_contamination
        threshold = float(np.quantile(scores, quantile_cutoff))
        threshold_selection_mode = f"empirical_quantile_{(1.0 - target_contamination)*100:.1f}pct"
    else:
        threshold_selection_mode = "pre_specified_threshold"

    flagged_mask = scores >= threshold
    flagged_count = int(np.sum(flagged_mask))
    flagged_rate = float(flagged_count / len(scores)) if len(scores) > 0 else 0.0

    report: Dict[str, Any] = {
        "partition": partition_name,
        "sample_count": len(scores),
        "target_contamination": target_contamination,
        "operating_threshold": round(threshold, 5),
        "threshold_selection_mode": threshold_selection_mode,
        "flagged_anomaly_count": flagged_count,
        "flagged_anomaly_rate_pct": round(flagged_rate * 100.0, 4),
        "score_distribution": dist,
    }

    if y_ground_truth is not None and len(np.unique(y_ground_truth)) >= 2:
        report["has_verified_labels"] = True
        sup_metrics = compute_comprehensive_metrics(y_ground_truth, scores, threshold, partition_name)
        report["supervised_metrics_on_benchmark"] = {
            "roc_auc": sup_metrics["roc_auc"],
            "pr_auc": sup_metrics["pr_auc"],
            "precision": sup_metrics["precision"],
            "recall": sup_metrics["recall"],
            "f1_score": sup_metrics["f1_score"],
            "confusion_matrix": sup_metrics["confusion_matrix"],
        }
    else:
        report["has_verified_labels"] = False
        report["supervised_metrics_on_benchmark"] = None
        report["uncomputable_notice"] = (
            "PR-AUC, ROC-AUC, Precision, and Recall are uncomputable without verified ground truth labels. "
            "Telemetry reflects statistical score distribution and flag rate only."
        )

    return report


def tune_operational_threshold(
    y_val: np.ndarray,
    val_scores: np.ndarray,
    target_fpr: float = 0.01,
    partition_name: str = "validation",
) -> Dict[str, Any]:
    """
    Selects operating threshold strictly on validation data under an FPR constraint.
    Raises ValueError if called on a held-out test partition.
    """
    if "test" in partition_name.lower() or "held_out" in partition_name.lower():
        raise PermissionError(
            f"EVALUATION SAFEGUARD VIOLATION: Threshold tuning attempted on '{partition_name}'. "
            f"Operating thresholds MUST be selected strictly on validation data."
        )

    return find_threshold_at_target_fpr(y_val, val_scores, target_fpr=target_fpr)


def benchmark_inference_latency(
    predict_fn: Callable[[np.ndarray], np.ndarray],
    sample_features: np.ndarray,
    n_warmup: int = 50,
    n_iterations: int = 500,
) -> Dict[str, Any]:
    """
    Measures empirical per-transaction inference latency and throughput.
    """
    # Single transaction slice shape (1, features)
    single_tx = sample_features[0:1] if sample_features.ndim > 1 else sample_features.reshape(1, -1)

    # Warmup
    for _ in range(n_warmup):
        _ = predict_fn(single_tx)

    # Timed runs
    latencies_ms = []
    for _ in range(n_iterations):
        t0 = time.perf_counter()
        _ = predict_fn(single_tx)
        t1 = time.perf_counter()
        latencies_ms.append((t1 - t0) * 1000.0)

    arr = np.array(latencies_ms)
    return {
        "iterations": n_iterations,
        "mean_latency_ms": round(float(np.mean(arr)), 4),
        "median_latency_ms": round(float(np.median(arr)), 4),
        "p95_latency_ms": round(float(np.percentile(arr, 95)), 4),
        "p99_latency_ms": round(float(np.percentile(arr, 99)), 4),
        "min_latency_ms": round(float(np.min(arr)), 4),
        "max_latency_ms": round(float(np.max(arr)), 4),
        "estimated_qps_single_thread": round(float(1000.0 / np.mean(arr)), 1) if np.mean(arr) > 0 else 0.0,
    }


def _compute_distribution(scores: np.ndarray) -> Dict[str, float]:
    arr = np.asarray(scores, dtype=np.float64)
    if len(arr) == 0:
        return {}
    return {
        "min": round(float(np.min(arr)), 5),
        "p25": round(float(np.percentile(arr, 25)), 5),
        "median": round(float(np.median(arr)), 5),
        "mean": round(float(np.mean(arr)), 5),
        "p75": round(float(np.percentile(arr, 75)), 5),
        "p90": round(float(np.percentile(arr, 90)), 5),
        "p95": round(float(np.percentile(arr, 95)), 5),
        "p99": round(float(np.percentile(arr, 99)), 5),
        "max": round(float(np.max(arr)), 5),
        "std": round(float(np.std(arr)), 5),
    }
