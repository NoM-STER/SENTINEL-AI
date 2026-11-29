"""
SENTINEL AI ML — Operational Evaluation Metrics & Threshold Selection
Provides comprehensive tabular fraud metrics:
- ROC-AUC and PR-AUC (Average Precision)
- Operational threshold tuning at fixed FPR (e.g. max 1% FPR) on validation
- Optimal F1 threshold tuning on validation
- Confusion matrices, Precision, Recall, Specificity, and F1
"""

from typing import Dict, Any, Tuple, Optional
import numpy as np
from sklearn.metrics import (
    roc_auc_score,
    average_precision_score,
    roc_curve,
    precision_recall_curve,
    confusion_matrix,
    precision_score,
    recall_score,
    f1_score,
)


def find_threshold_at_target_fpr(
    y_true: np.ndarray,
    y_proba: np.ndarray,
    target_fpr: float = 0.01
) -> Dict[str, Any]:
    """
    Finds the operating threshold on validation data that satisfies FPR <= target_fpr.
    Returns threshold, achieved FPR, achieved Recall, and achieved Precision.
    """
    fpr, tpr, thresholds = roc_curve(y_true, y_proba)

    # Filter for all thresholds where fpr <= target_fpr
    valid_mask = fpr <= target_fpr
    if not np.any(valid_mask):
        # Fallback to the lowest FPR point
        idx = 0
    else:
        # Choose the point with the highest TPR (recall) among those where fpr <= target_fpr
        valid_indices = np.where(valid_mask)[0]
        # Maximize TPR among valid FPRs
        best_sub_idx = np.argmax(tpr[valid_indices])
        idx = valid_indices[best_sub_idx]

    threshold = float(thresholds[idx])
    # Handle infinite threshold from roc_curve
    if np.isinf(threshold):
        threshold = 1.0

    y_pred = (y_proba >= threshold).astype(int)
    achieved_prec = float(precision_score(y_true, y_pred, zero_division=0))
    achieved_rec = float(recall_score(y_true, y_pred, zero_division=0))
    achieved_f1 = float(f1_score(y_true, y_pred, zero_division=0))
    achieved_fpr = float(fpr[idx])

    return {
        "strategy": "fixed_fpr",
        "target_fpr": target_fpr,
        "threshold": threshold,
        "achieved_fpr": achieved_fpr,
        "achieved_recall": achieved_rec,
        "achieved_precision": achieved_prec,
        "achieved_f1": achieved_f1,
    }


def find_threshold_max_f1(
    y_true: np.ndarray,
    y_proba: np.ndarray
) -> Dict[str, Any]:
    """
    Finds the threshold that maximizes the F1 score on validation data.
    """
    precisions, recalls, thresholds = precision_recall_curve(y_true, y_proba)
    # pr_curve thresholds has length len(precisions) - 1
    f1_scores = np.zeros_like(thresholds)
    for i, t in enumerate(thresholds):
        p = precisions[i]
        r = recalls[i]
        if (p + r) > 0:
            f1_scores[i] = 2 * (p * r) / (p + r)
        else:
            f1_scores[i] = 0.0

    best_idx = int(np.argmax(f1_scores)) if len(f1_scores) > 0 else 0
    best_threshold = float(thresholds[best_idx]) if len(thresholds) > 0 else 0.5

    y_pred = (y_proba >= best_threshold).astype(int)
    achieved_prec = float(precision_score(y_true, y_pred, zero_division=0))
    achieved_rec = float(recall_score(y_true, y_pred, zero_division=0))
    achieved_f1 = float(f1_score(y_true, y_pred, zero_division=0))

    return {
        "strategy": "max_f1",
        "threshold": best_threshold,
        "achieved_precision": achieved_prec,
        "achieved_recall": achieved_rec,
        "achieved_f1": achieved_f1,
    }


def compute_comprehensive_metrics(
    y_true: np.ndarray,
    y_proba: np.ndarray,
    threshold: float,
    partition_name: str = "evaluation"
) -> Dict[str, Any]:
    """
    Computes complete performance report at the specified operating threshold:
    - ROC-AUC
    - PR-AUC (Average Precision)
    - Confusion Matrix (TN, FP, FN, TP)
    - Precision, Recall, Specificity, F1
    - Achieved FPR
    """
    roc_auc = float(roc_auc_score(y_true, y_proba))
    pr_auc = float(average_precision_score(y_true, y_proba))

    y_pred = (y_proba >= threshold).astype(int)
    cm = confusion_matrix(y_true, y_pred)
    tn, fp, fn, tp = [int(v) for v in cm.ravel()]

    total = tn + fp + fn + tp
    legit_total = tn + fp
    fraud_total = fn + tp

    precision = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    specificity = float(tn / (tn + fp)) if (tn + fp) > 0 else 0.0
    fpr = float(fp / (tn + fp)) if (tn + fp) > 0 else 0.0
    f1 = float(2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return {
        "partition": partition_name,
        "sample_count": total,
        "fraud_count": fraud_total,
        "legit_count": legit_total,
        "fraud_prevalence_pct": round(fraud_total / total * 100.0, 4) if total > 0 else 0.0,
        "roc_auc": round(roc_auc, 5),
        "pr_auc": round(pr_auc, 5),
        "operating_threshold": round(threshold, 5),
        "confusion_matrix": {
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "tp": tp,
            "matrix_2x2": [[tn, fp], [fn, tp]]
        },
        "precision": round(precision, 5),
        "recall": round(recall, 5),
        "specificity": round(specificity, 5),
        "false_positive_rate": round(fpr, 5),
        "f1_score": round(f1, 5),
    }
