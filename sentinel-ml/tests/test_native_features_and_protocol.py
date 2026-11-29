"""
Unit and integration tests for Sentinel-Native Feature Extraction, Schema Validation,
and the Unified Evaluation & Experiment Protocol:
- Temporal causality in rolling velocity (future events > T_tx strictly ignored)
- Cold-start handling and Z-score bounding
- Device trust matching and impossible travel detection
- Card network code mapping
- UTC hour and day-of-week extraction
- Schema validation, bounds checking, and NaN rejection
- Unified evaluation framework (supervised vs unsupervised, label verification guards)
- Operating threshold tuning safeguard (PermissionError on test partitions)
- Latency benchmarking utility
"""

import unittest
from datetime import datetime, timezone
import numpy as np

from src.features.native_features import (
    NATIVE_FEATURE_NAMES,
    compute_amount_zscore,
    compute_velocity_60s,
    compute_device_trust_match,
    compute_impossible_travel_flag,
    compute_card_network_code,
    compute_utc_hour_of_day,
    compute_utc_day_of_week,
    NativeFeatureExtractor,
)
from src.evaluation.unified_evaluation import (
    evaluate_supervised,
    evaluate_unsupervised_anomaly,
    tune_operational_threshold,
    benchmark_inference_latency,
)


class TestNativeFeaturesAndProtocol(unittest.TestCase):

    def test_amount_zscore_cold_start_and_clamping(self):
        """Verify cold start returns 0.0 and extreme values are safely clamped to [-5.0, 50.0]."""
        # Cold start (unseasoned, tx_count None or 0)
        self.assertEqual(compute_amount_zscore(500.0, None, None, None), 0.0)
        self.assertEqual(compute_amount_zscore(500.0, 100.0, 20.0, 0), 0.0)
        self.assertEqual(compute_amount_zscore(500.0, None, 20.0, 5), 0.0)

        # Standard seasoned calculation: (200 - 100) / max(10, 20) = 100 / 20 = 5.0
        self.assertAlmostEqual(compute_amount_zscore(200.0, 100.0, 20.0, 10), 5.0)

        # Small std dev clamped to minimum 10.0: (150 - 100) / max(10, 2) = 50 / 10 = 5.0
        self.assertAlmostEqual(compute_amount_zscore(150.0, 100.0, 2.0, 10), 5.0)

        # Extreme values clamped
        self.assertEqual(compute_amount_zscore(100000.0, 100.0, 10.0, 10), 50.0)
        self.assertEqual(compute_amount_zscore(0.01, 1000.0, 10.0, 10), -5.0)

    def test_velocity_temporal_causality(self):
        """Verify rolling velocity excludes future timestamps and counts past 60s events."""
        current_t = 1_700_000_000_000  # ms

        # Past events within 60s
        t_minus_10s = current_t - 10_000
        t_minus_30s = current_t - 30_000
        t_minus_59s = current_t - 59_000
        # Past events outside 60s (> 60000ms ago)
        t_minus_61s = current_t - 61_000
        t_minus_120s = current_t - 120_000
        # FUTURE events (lookahead leakage attempt)
        t_future_10s = current_t + 10_000
        t_future_50s = current_t + 50_000

        timestamps = [
            t_minus_120s,
            t_minus_61s,
            t_minus_59s,
            t_minus_30s,
            t_minus_10s,
            current_t,
            t_future_10s,
            t_future_50s,
        ]

        # In [current_t - 60000, current_t]: t_minus_59s, t_minus_30s, t_minus_10s, current_t = 4 events
        velocity = compute_velocity_60s(current_t, timestamps)
        self.assertEqual(velocity, 4)

        # Empty or None history defaults to 1 (the current tx itself)
        self.assertEqual(compute_velocity_60s(current_t, None), 1)
        self.assertEqual(compute_velocity_60s(current_t, []), 1)

    def test_device_trust_match(self):
        """Verify device fingerprint matching returns 1 (match), 0 (mismatch), -1 (unassigned/unseasoned)."""
        self.assertEqual(compute_device_trust_match("DEV_ABC123", "DEV_ABC123"), 1)
        self.assertEqual(compute_device_trust_match("dev_abc123", "DEV_ABC123"), 1)
        self.assertEqual(compute_device_trust_match("DEV_UNKNOWN", "DEV_ABC123"), 0)
        self.assertEqual(compute_device_trust_match(None, "DEV_ABC123"), -1)
        self.assertEqual(compute_device_trust_match("DEV_UNASSIGNED", "DEV_ABC123"), -1)
        self.assertEqual(compute_device_trust_match("DEV_ABC123", None), -1)

    def test_impossible_travel_flag(self):
        """Verify travel speed violation flags < 30min city changes with strict temporal ordering."""
        t_now = 1_700_000_000_000
        t_20_min_ago = t_now - (20 * 60 * 1000)
        t_45_min_ago = t_now - (45 * 60 * 1000)

        # Same location -> 0
        self.assertEqual(
            compute_impossible_travel_flag("New York", t_now, "New York", t_20_min_ago),
            0,
        )

        # Different location < 30 min -> 1
        self.assertEqual(
            compute_impossible_travel_flag("London", t_now, "New York", t_20_min_ago),
            1,
        )

        # Different location >= 30 min -> 0
        self.assertEqual(
            compute_impossible_travel_flag("London", t_now, "New York", t_45_min_ago),
            0,
        )

        # Out-of-order or future last_seen -> 0 (no false violation from malformed data)
        t_future = t_now + 10_000
        self.assertEqual(
            compute_impossible_travel_flag("London", t_now, "New York", t_future),
            0,
        )

        # Missing location or timestamp -> 0
        self.assertEqual(
            compute_impossible_travel_flag("London", t_now, None, t_20_min_ago),
            0,
        )

    def test_card_network_code(self):
        """Verify card brand prefix mapping into discrete codes."""
        self.assertEqual(compute_card_network_code("Visa ****1234"), 1)
        self.assertEqual(compute_card_network_code("visa 4111"), 1)
        self.assertEqual(compute_card_network_code("Mastercard ****5678"), 2)
        self.assertEqual(compute_card_network_code("Amex ****0001"), 3)
        self.assertEqual(compute_card_network_code("American Express ****0002"), 3)
        self.assertEqual(compute_card_network_code("Discover ****9999"), 4)
        self.assertEqual(compute_card_network_code("Diners Club"), 0)
        self.assertEqual(compute_card_network_code(None), 0)

    def test_utc_temporal_extraction(self):
        """Verify deterministic UTC hour and day-of-week extraction."""
        # 2026-01-05 14:30:00 UTC (Monday)
        dt = datetime(2026, 1, 5, 14, 30, 0, tzinfo=timezone.utc)
        ts_ms = int(dt.timestamp() * 1000)

        self.assertEqual(compute_utc_hour_of_day(ts_ms), 14)
        self.assertEqual(compute_utc_day_of_week(ts_ms), 1)  # Monday = 1

        # 2026-01-11 23:45:00 UTC (Sunday)
        dt_sun = datetime(2026, 1, 11, 23, 45, 0, tzinfo=timezone.utc)
        ts_sun_ms = int(dt_sun.timestamp() * 1000)
        self.assertEqual(compute_utc_hour_of_day(ts_sun_ms), 23)
        self.assertEqual(compute_utc_day_of_week(ts_sun_ms), 7)  # Sunday = 7

    def test_native_feature_extractor_and_validation(self):
        """Verify vector extraction generates valid (9,) float32 tensor matching schema."""
        tx = {
            "amount": 250.0,
            "timestamp": 1_700_000_000_000,
            "vpnOrTor": True,
            "deviceHash": "DEV_USER1_MAIN",
            "location": "San Francisco",
            "cardMasked": "Visa ****1234",
        }
        profile = {
            "historicalAverageAmount": 100.0,
            "standardDeviation": 30.0,
            "transactionCount": 15,
            "trustedDeviceHash": "DEV_USER1_MAIN",
            "lastSeenLocation": "San Francisco",
            "lastSeenTimestamp": 1_700_000_000_000 - 3600_000,
        }
        session_ts = [1_700_000_000_000 - 15000, 1_700_000_000_000]

        vec = NativeFeatureExtractor.extract_vector(tx, profile, session_ts)
        self.assertEqual(vec.shape, (9,))
        self.assertEqual(vec.dtype, np.float32)

        # Validate vector against schema
        is_valid, violations = NativeFeatureExtractor.validate_vector(vec)
        self.assertTrue(is_valid, f"Violations: {violations}")

        # Check values
        self.assertEqual(vec[0], 250.0)  # amount
        self.assertAlmostEqual(vec[1], 5.0)  # zscore: (250-100)/30 = 5.0
        self.assertEqual(vec[2], 2.0)  # velocity: 2 txs in 60s
        self.assertEqual(vec[3], 1.0)  # is_vpn_tor: True
        self.assertEqual(vec[4], 1.0)  # device_trust_match: 1
        self.assertEqual(vec[5], 0.0)  # impossible_travel_flag: 0 (same city)
        self.assertEqual(vec[6], 1.0)  # card_network_code: 1 (Visa)

    def test_schema_validator_catches_violations(self):
        """Verify validator flags invalid amounts, out-of-range categorical codes, and NaNs."""
        # Non-positive amount
        bad_vec1 = np.array([-10.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 12.0, 3.0], dtype=np.float32)
        valid, violations = NativeFeatureExtractor.validate_vector(bad_vec1)
        self.assertFalse(valid)
        self.assertTrue(any("amount must be > 0.0" in v for v in violations))

        # NaN present
        bad_vec2 = np.array([50.0, np.nan, 1.0, 0.0, 1.0, 0.0, 1.0, 12.0, 3.0], dtype=np.float32)
        valid, violations = NativeFeatureExtractor.validate_vector(bad_vec2)
        self.assertFalse(valid)
        self.assertTrue(any("NaN" in v for v in violations))

        # Invalid categorical / flag
        bad_vec3 = np.array([50.0, 1.0, 1.0, 2.0, 1.0, 0.0, 1.0, 12.0, 3.0], dtype=np.float32)
        valid, violations = NativeFeatureExtractor.validate_vector(bad_vec3)
        self.assertFalse(valid)
        self.assertTrue(any("is_vpn_tor" in v for v in violations))

    def test_unified_evaluation_label_verification_guard(self):
        """Verify supervised evaluation gracefully flags uncomputability when labels are missing."""
        y_proba = np.array([0.1, 0.2, 0.8, 0.9])

        # Missing labels (unlabeled traffic)
        res_unlabeled = evaluate_supervised(None, y_proba, threshold=0.5, partition_name="live_traffic")
        self.assertFalse(res_unlabeled["has_verified_labels"])
        self.assertIsNone(res_unlabeled["roc_auc"])
        self.assertIsNone(res_unlabeled["pr_auc"])
        self.assertIn("Ground-truth labels (y_true) are absent", res_unlabeled["uncomputable_reason"])

        # Single class only (cannot compute AUC)
        res_single_class = evaluate_supervised(np.array([0, 0, 0, 0]), y_proba, threshold=0.5)
        self.assertFalse(res_single_class["has_verified_labels"])
        self.assertIsNone(res_single_class["roc_auc"])

    def test_unsupervised_anomaly_evaluation(self):
        """Verify unsupervised anomaly evaluation computes score distributions and contamination cutoffs."""
        np.random.seed(42)
        scores = np.concatenate([np.random.exponential(1.0, size=990), np.random.uniform(10.0, 20.0, size=10)])

        # Evaluation without ground truth
        res_unlabeled = evaluate_unsupervised_anomaly(
            scores,
            target_contamination=0.01,
            partition_name="unlabeled_stream",
        )
        self.assertFalse(res_unlabeled["has_verified_labels"])
        self.assertEqual(res_unlabeled["sample_count"], 1000)
        self.assertGreater(res_unlabeled["operating_threshold"], 0.0)
        self.assertEqual(res_unlabeled["flagged_anomaly_count"], 10)  # top 1% of 1000 = 10
        self.assertIn("score_distribution", res_unlabeled)
        self.assertIsNone(res_unlabeled["supervised_metrics_on_benchmark"])

        # Controlled evaluation with ground truth benchmark
        y_benchmark = np.zeros(1000, dtype=int)
        y_benchmark[-10:] = 1  # 10 anomalous transactions
        res_benchmark = evaluate_unsupervised_anomaly(
            scores,
            target_contamination=0.01,
            partition_name="benchmark_test",
            y_ground_truth=y_benchmark,
        )
        self.assertTrue(res_benchmark["has_verified_labels"])
        self.assertIsNotNone(res_benchmark["supervised_metrics_on_benchmark"])
        self.assertEqual(res_benchmark["supervised_metrics_on_benchmark"]["roc_auc"], 1.0)

    def test_threshold_tuning_safeguard(self):
        """Verify tune_operational_threshold prohibits tuning on test or held-out folds."""
        y_test = np.array([0, 0, 0, 1, 1])
        scores_test = np.array([0.1, 0.2, 0.3, 0.8, 0.9])

        # Attempting tuning on test partition must raise PermissionError
        with self.assertRaises(PermissionError):
            tune_operational_threshold(y_test, scores_test, target_fpr=0.01, partition_name="test_fold")

        with self.assertRaises(PermissionError):
            tune_operational_threshold(y_test, scores_test, target_fpr=0.01, partition_name="held_out_eval")

        # Validation partition succeeds
        res = tune_operational_threshold(y_test, scores_test, target_fpr=0.5, partition_name="validation")
        self.assertIn("threshold", res)

    def test_latency_benchmarking(self):
        """Verify inference latency benchmarking computes statistical percentiles."""
        sample_feat = np.ones((1, 9), dtype=np.float32)

        def dummy_model(x: np.ndarray) -> np.ndarray:
            return np.array([0.15])

        bench = benchmark_inference_latency(dummy_model, sample_feat, n_warmup=10, n_iterations=100)
        self.assertEqual(bench["iterations"], 100)
        self.assertGreater(bench["mean_latency_ms"], 0.0)
        self.assertGreater(bench["p95_latency_ms"], 0.0)
        self.assertGreater(bench["estimated_qps_single_thread"], 0.0)


if __name__ == "__main__":
    unittest.main()
