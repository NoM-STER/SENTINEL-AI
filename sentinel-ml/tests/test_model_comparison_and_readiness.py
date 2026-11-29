"""
SENTINEL AI ML — Phase 10 Model Comparison & Dataset Readiness Unit Tests
Tests:
1. Split integrity and chronological temporal boundaries (Train < Val < Test).
2. Data leakage prevention: target not in features, PII/post-outcome columns excluded.
3. Metric calculations: PR-AUC, ROC-AUC, operating threshold selection at fixed FPR.
4. Operational alert budget metrics calculation (1%, 2%, 5% risk tiers).
5. Native dataset readiness evaluation: confirms blockers and insufficient verified labels.
6. Single-sample inference latency benchmarking structure.
"""

import os
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd

from src.data.split_dataset import compute_chronological_split
from src.features.native_features import NATIVE_FEATURE_NAMES, NativeFeatureExtractor
from src.evaluation.metrics import (
    compute_comprehensive_metrics,
    find_threshold_at_target_fpr,
    find_threshold_max_f1,
)
from src.evaluation.unified_evaluation import (
    evaluate_supervised,
    evaluate_unsupervised_anomaly,
    benchmark_inference_latency,
)
from src.models.train_supervised_benchmarks import compute_alert_budget_metrics


class TestModelComparisonAndReadiness(unittest.TestCase):

    def setUp(self):
        np.random.seed(42)
        self.n_samples = 1000
        self.y_true = (np.random.rand(self.n_samples) < 0.05).astype(int)
        # Synthetic probabilities with slight discrimination
        self.y_proba = np.clip(
            self.y_true * 0.4 + np.random.beta(1, 10, size=self.n_samples),
            0.0, 1.0
        )

    # 1. Chronological split integrity
    def test_chronological_split_integrity(self):
        df = pd.DataFrame({
            "TransactionID": range(1000),
            "TransactionDT": np.linspace(100000, 200000, 1000),
            "isFraud": np.random.choice([0, 1], 1000, p=[0.96, 0.04]),
            "feature_1": np.random.randn(1000),
        })

        train_df, val_df, test_df, meta = compute_chronological_split(
            df, train_ratio=0.70, val_ratio=0.15, test_ratio=0.15,
            time_col="TransactionDT", target_col="isFraud"
        )

        self.assertEqual(len(train_df), 700)
        self.assertEqual(len(val_df), 150)
        self.assertEqual(len(test_df), 150)

        # Verify strict temporal non-overlap
        self.assertLessEqual(train_df["TransactionDT"].max(), val_df["TransactionDT"].min())
        self.assertLessEqual(val_df["TransactionDT"].max(), test_df["TransactionDT"].min())

    # 2. Leakage check: target and forbidden columns
    def test_feature_contract_leakage_guards(self):
        forbidden_columns = [
            "isFraud", "target_label", "risk_score", "verdict",
            "dominant_threat", "analyst_status", "ip_address", "user_name"
        ]
        for col in forbidden_columns:
            self.assertNotIn(col, NATIVE_FEATURE_NAMES)

        self.assertEqual(len(NATIVE_FEATURE_NAMES), 9)

    # 3. Supervised metrics calculation and fixed FPR threshold tuning
    def test_metrics_and_fixed_fpr_tuning(self):
        thresh_info = find_threshold_at_target_fpr(self.y_true, self.y_proba, target_fpr=0.01)
        self.assertIn("threshold", thresh_info)
        self.assertLessEqual(thresh_info["achieved_fpr"], 0.015)  # Within discrete step tolerance

        metrics = compute_comprehensive_metrics(
            self.y_true, self.y_proba, thresh_info["threshold"], partition_name="test_partition"
        )
        self.assertIn("roc_auc", metrics)
        self.assertIn("pr_auc", metrics)
        self.assertIn("precision", metrics)
        self.assertIn("recall", metrics)
        self.assertIn("confusion_matrix", metrics)
        self.assertGreaterEqual(metrics["roc_auc"], 0.5)

    # 4. Operational alert budget metrics calculation
    def test_alert_budget_metrics_calculation(self):
        budgets = [0.01, 0.02, 0.05]
        res = compute_alert_budget_metrics(self.y_true, self.y_proba, budgets)

        for b in budgets:
            key = f"alert_budget_{int(b * 100)}pct"
            self.assertIn(key, res)
            b_info = res[key]
            # Flagged rate should closely match budget fraction
            self.assertAlmostEqual(b_info["flagged_rate"], b, places=2)
            self.assertGreaterEqual(b_info["precision"], 0.0)
            self.assertGreaterEqual(b_info["recall"], 0.0)

    # 5. Native dataset readiness evaluation
    def test_native_dataset_readiness_audit_file(self):
        audit_file = Path("artifacts/native_dataset_readiness_audit.json")
        self.assertTrue(audit_file.exists(), "native_dataset_readiness_audit.json must exist in artifacts")

        with open(audit_file, "r", encoding="utf-8") as f:
            audit = json.load(f)

        self.assertEqual(audit["native_dataset_readiness_decision"], "Insufficient verified labels")
        self.assertIn("blockers", audit)
        self.assertGreaterEqual(len(audit["blockers"]), 3)
        self.assertEqual(audit["total_sqlite_transactions"], 2325)
        self.assertEqual(audit["label_lifecycle_breakdown"]["CONFIRMED_FRAUD"]["count"], 20)
        self.assertEqual(audit["label_lifecycle_breakdown"]["UNMATURED"]["count"], 2284)

    # 6. Single-sample inference latency benchmarking
    def test_inference_latency_benchmarking(self):
        # Mock simple fast predictor
        dummy_weights = np.ones((9, 1), dtype=np.float32)
        def predict_fn(x):
            return 1.0 / (1.0 + np.exp(-np.dot(x, dummy_weights)))

        sample_x = np.random.randn(1, 9).astype(np.float32)
        latency = benchmark_inference_latency(predict_fn, sample_x, n_warmup=10, n_iterations=50)

        self.assertIn("mean_latency_ms", latency)
        self.assertIn("p95_latency_ms", latency)
        self.assertIn("p99_latency_ms", latency)
        self.assertGreater(latency["mean_latency_ms"], 0.0)


if __name__ == "__main__":
    unittest.main()
