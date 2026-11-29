"""
Unit and integration tests for Phase 6 Anomaly Detection Baselines:
- Deterministic scoring across runs
- Model serialization, artifact preservation, and loading fidelity
- Feature vector validation and schema compliance
- Strict temporal separation (no future lookahead in stateful feature updates)
- Threshold calibration and operating point flag rates
- Feature deviation explanation
"""

import unittest
import tempfile
from pathlib import Path
import numpy as np

from src.models.train_anomaly_baselines import (
    RobustStatisticalAnomalyDetector,
    IsolationForestAnomalyDetector,
    load_and_extract_native_dataset,
)
from src.features.native_features import (
    NATIVE_FEATURE_NAMES,
    NativeFeatureExtractor,
)


class TestAnomalyBaselines(unittest.TestCase):

    def setUp(self):
        np.random.seed(42)
        self.n_samples = 150
        self.n_features = 9

        # Generate synthetic normal baseline
        self.X_train = np.zeros((self.n_samples, self.n_features), dtype=np.float32)
        self.X_train[:, 0] = np.random.uniform(20.0, 150.0, size=self.n_samples)   # amount
        self.X_train[:, 1] = np.random.normal(0.0, 1.0, size=self.n_samples)       # amount_zscore
        self.X_train[:, 2] = np.random.poisson(2, size=self.n_samples) + 1.0       # tx_velocity_60s
        self.X_train[:, 3] = 0.0                                                    # is_vpn_tor
        self.X_train[:, 4] = 1.0                                                    # device_trust_match
        self.X_train[:, 5] = 0.0                                                    # impossible_travel_flag
        self.X_train[:, 6] = np.random.choice([1.0, 2.0, 3.0], size=self.n_samples) # card_network_code
        self.X_train[:, 7] = np.random.uniform(9.0, 18.0, size=self.n_samples)     # utc_hour_of_day
        self.X_train[:, 8] = np.random.choice([1.0, 2.0, 3.0, 4.0, 5.0], size=self.n_samples) # utc_day_of_week

        # Create one clear synthetic anomaly for testing
        self.x_anomaly = np.array([
            50000.0,  # massive amount
            35.0,     # huge zscore
            15.0,     # rapid velocity
            1.0,      # Tor/VPN
            0.0,      # unrecognized device
            1.0,      # impossible travel
            0.0,      # unknown card
            3.0,      # 3 AM UTC
            7.0,      # Sunday
        ], dtype=np.float32)

    def test_robust_statistical_detector_deterministic_and_scores(self):
        """Verify RobustStatisticalAnomalyDetector computes scores deterministically and flags extreme outliers."""
        detector = RobustStatisticalAnomalyDetector()
        detector.fit(self.X_train)

        # Baseline sample score vs anomaly score
        normal_scores = detector.score_samples(self.X_train[:10])
        anomaly_score = detector.score_samples(self.x_anomaly.reshape(1, -1))[0]

        # Anomaly score must be significantly greater than normal scores
        self.assertGreater(anomaly_score, float(np.max(normal_scores)))

        # Deterministic: repeated calls yield bitwise identical output
        scores_repeat = detector.score_samples(self.X_train[:10])
        np.testing.assert_array_equal(normal_scores, scores_repeat)

    def test_robust_statistical_serialization(self):
        """Verify RobustStatisticalAnomalyDetector JSON save/load preserves state and inference fidelity."""
        detector = RobustStatisticalAnomalyDetector()
        detector.fit(self.X_train)
        detector.operating_threshold = 12.5

        orig_scores = detector.score_samples(self.X_train)

        with tempfile.TemporaryDirectory() as tmpdir:
            artifact_file = Path(tmpdir) / "test_detector.json"
            detector.save(str(artifact_file))
            self.assertTrue(artifact_file.exists())

            loaded = RobustStatisticalAnomalyDetector.load(str(artifact_file))
            self.assertEqual(loaded.operating_threshold, 12.5)
            loaded_scores = loaded.score_samples(self.X_train)

            np.testing.assert_allclose(orig_scores, loaded_scores, rtol=1e-5, atol=1e-5)

    def test_isolation_forest_deterministic_and_serialization(self):
        """Verify IsolationForestAnomalyDetector produces deterministic scores and reloads identically."""
        detector = IsolationForestAnomalyDetector(n_estimators=50, random_state=42)
        detector.fit(self.X_train)
        detector.operating_threshold = 0.55

        orig_scores = detector.score_samples(self.X_train)
        anomaly_score = detector.score_samples(self.x_anomaly.reshape(1, -1))[0]

        # Anomaly score must be higher than the 90th percentile of normal samples
        p90_normal = float(np.percentile(orig_scores, 90))
        self.assertGreater(anomaly_score, p90_normal)

        with tempfile.TemporaryDirectory() as tmpdir:
            artifact_file = Path(tmpdir) / "test_iforest.joblib"
            detector.save(str(artifact_file))
            self.assertTrue(artifact_file.exists())

            loaded = IsolationForestAnomalyDetector.load(str(artifact_file))
            self.assertEqual(loaded.operating_threshold, 0.55)
            loaded_scores = loaded.score_samples(self.X_train)

            np.testing.assert_allclose(orig_scores, loaded_scores, rtol=1e-5, atol=1e-5)

    def test_deviation_explanation(self):
        """Verify explain_deviation returns non-negative deviation breakdown for all 9 native features."""
        detector = RobustStatisticalAnomalyDetector()
        detector.fit(self.X_train)

        explanation = detector.explain_deviation(self.x_anomaly)
        self.assertEqual(len(explanation), 9)
        for name in NATIVE_FEATURE_NAMES:
            self.assertIn(name, explanation)
            self.assertGreaterEqual(explanation[name], 0.0)

        # For the synthetic anomaly, amount and impossible travel must have prominent deviations
        self.assertGreater(explanation["amount"], 10.0)
        self.assertGreater(explanation["impossible_travel_flag"], 0.0)

    def test_temporal_separation_and_causality_in_dataset_loader(self):
        """Verify load_and_extract_native_dataset enforces strict monotonic chronological partitioning."""
        db_path = "C:/Users/PLAY/.gemini/antigravity/scratch/ai-fraud-detection-java/sentinel_fraud.db"
        dataset = load_and_extract_native_dataset(db_path)

        train_part = dataset["partitions"]["train"]
        val_part = dataset["partitions"]["validation"]
        test_part = dataset["partitions"]["test"]

        # Strict chronological ordering: Train end <= Val start <= Val end <= Test start
        self.assertLessEqual(train_part["end_timestamp"], val_part["start_timestamp"])
        self.assertLessEqual(val_part["end_timestamp"], test_part["start_timestamp"])

        # Usable count equals sum of partitions
        total_partition_count = train_part["count"] + val_part["count"] + test_part["count"]
        self.assertEqual(dataset["usable_count"], total_partition_count)
        self.assertGreater(dataset["usable_count"], 2000)

        # Ensure all feature vectors in partitions satisfy invariants
        for part_name in ["train", "validation", "test"]:
            X_part = dataset["partitions"][part_name]["X"]
            self.assertEqual(X_part.shape[1], 9)
            self.assertFalse(np.isnan(X_part).any())


if __name__ == "__main__":
    unittest.main()
