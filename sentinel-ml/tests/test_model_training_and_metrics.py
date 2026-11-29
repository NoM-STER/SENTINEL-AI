"""
Unit and integration tests for Model Training, Serialization, Metrics, and Reproducibility:
- Metrics calculation (ROC-AUC, PR-AUC, Confusion Matrix, FPR constraints)
- Threshold selection strategies on validation
- Model training and prediction shape
- Model serialization (save/load) and inference fidelity
- Deterministic training reproducibility with random_state
"""

import unittest
import tempfile
from pathlib import Path
import numpy as np
import xgboost as xgb

from src.evaluation.metrics import (
    compute_comprehensive_metrics,
    find_threshold_at_target_fpr,
    find_threshold_max_f1,
)
from src.models.train_xgboost import detect_and_test_device


class TestModelTrainingAndMetrics(unittest.TestCase):

    def setUp(self):
        np.random.seed(42)
        self.n_samples = 200
        self.n_features = 8
        self.X_train = np.random.randn(self.n_samples, self.n_features).astype(np.float32)
        # Synthetic fraud with ~5% prevalence
        self.y_train = np.random.choice([0, 1], size=self.n_samples, p=[0.95, 0.05])

        self.X_val = np.random.randn(50, self.n_features).astype(np.float32)
        self.y_val = np.random.choice([0, 1], size=50, p=[0.95, 0.05])

    def test_metrics_calculation_and_fpr_threshold(self):
        """Verify ROC-AUC, PR-AUC, and fixed-FPR threshold calculation."""
        y_true = np.array([0, 0, 0, 0, 0, 0, 0, 0, 1, 1])
        y_proba = np.array([0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.85, 0.9])

        # Test threshold finding at target FPR = 0.0 (no false positives allowed)
        res_fpr = find_threshold_at_target_fpr(y_true, y_proba, target_fpr=0.0)
        self.assertLessEqual(res_fpr["achieved_fpr"], 0.0)
        self.assertGreater(res_fpr["threshold"], 0.4)

        # Test comprehensive metrics
        metrics = compute_comprehensive_metrics(y_true, y_proba, threshold=res_fpr["threshold"], partition_name="test")
        self.assertEqual(metrics["roc_auc"], 1.0)
        self.assertEqual(metrics["pr_auc"], 1.0)
        self.assertEqual(metrics["confusion_matrix"]["fp"], 0)
        self.assertEqual(metrics["confusion_matrix"]["tp"], 2)

    def test_max_f1_threshold(self):
        """Verify max F1 threshold calculation finds the optimal F1 operating point."""
        y_true = np.array([0, 0, 0, 0, 1, 1])
        y_proba = np.array([0.1, 0.2, 0.3, 0.4, 0.6, 0.8])
        res_f1 = find_threshold_max_f1(y_true, y_proba)
        self.assertGreater(res_f1["achieved_f1"], 0.8)
        self.assertGreaterEqual(res_f1["threshold"], 0.5)

    def test_model_training_and_prediction_shape(self):
        """Verify XGBoost training and prediction output dimensions."""
        model = xgb.XGBClassifier(
            n_estimators=10,
            max_depth=3,
            learning_rate=0.1,
            tree_method="hist",
            device="cpu",
            random_state=42
        )
        model.fit(self.X_train, self.y_train)

        probas = model.predict_proba(self.X_val)
        self.assertEqual(probas.shape, (len(self.X_val), 2))
        # Probabilities sum to 1.0
        np.testing.assert_allclose(probas.sum(axis=1), np.ones(len(self.X_val)), rtol=1e-5)

    def test_model_serialization_and_loading(self):
        """Verify model saving and loading produces bitwise identical predictions."""
        model = xgb.XGBClassifier(
            n_estimators=10,
            max_depth=3,
            learning_rate=0.1,
            tree_method="hist",
            device="cpu",
            random_state=42
        )
        model.fit(self.X_train, self.y_train)
        orig_probas = model.predict_proba(self.X_val)

        with tempfile.TemporaryDirectory() as tmp_dir:
            model_path = Path(tmp_dir) / "test_model.json"
            model.save_model(model_path)
            self.assertTrue(model_path.exists())

            loaded_model = xgb.XGBClassifier()
            loaded_model.load_model(model_path)
            loaded_probas = loaded_model.predict_proba(self.X_val)

            np.testing.assert_allclose(orig_probas, loaded_probas, rtol=1e-6)

    def test_reproducibility_with_seed(self):
        """Verify identical random seeds produce identical models and predictions."""
        m1 = xgb.XGBClassifier(n_estimators=15, max_depth=3, random_state=42, tree_method="hist", device="cpu")
        m1.fit(self.X_train, self.y_train)
        p1 = m1.predict_proba(self.X_val)

        m2 = xgb.XGBClassifier(n_estimators=15, max_depth=3, random_state=42, tree_method="hist", device="cpu")
        m2.fit(self.X_train, self.y_train)
        p2 = m2.predict_proba(self.X_val)

        np.testing.assert_allclose(p1, p2, rtol=1e-6)

    def test_device_detection(self):
        """Verify device detection handles cuda and fallback cleanly."""
        device, msg = detect_and_test_device("cpu")
        self.assertEqual(device, "cpu")

        # Probing cuda should not crash even if device probe runs
        dev_cuda, msg_cuda = detect_and_test_device("cuda")
        self.assertIn(dev_cuda, ["cuda", "cpu"])


if __name__ == "__main__":
    unittest.main()
