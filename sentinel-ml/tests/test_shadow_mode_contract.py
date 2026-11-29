"""
Unit tests for Shadow-Mode Event Contract, Telemetry Metrics, and Comparison Engine.
Verifies privacy guarantees, metric counter accuracy, and unverified outcome guards.
"""

import unittest
import uuid

from src.inference.contract import InferenceStatus
from src.inference.shadow import (
    ShadowInferenceEvent,
    ShadowMetrics,
    ShadowComparisonEngine,
)


class TestShadowModeContract(unittest.TestCase):

    def test_shadow_event_serialization_and_score_safety(self):
        """Verifies round-trip serialization and score null-safety on failures."""
        # Successful event with score
        success_event = ShadowInferenceEvent(
            event_id="EVT-001",
            timestamp_ms=1792050734000,
            contract_version="1.0.0",
            schema_version="2.0.0",
            transaction_id="TX-1001",
            model_id="sentinel-shadow-gbdt",
            model_version="1.0.0",
            inference_status=InferenceStatus.SUCCESS,
            fraud_risk_score=0.45,
            calibrated_probability=0.038,
            latency_ms=1.12,
            live_verdict="APPROVED",
            live_risk_score=20,
            live_dominant_threat="Normal Cadence",
        )
        self.assertTrue(success_event.is_prediction_available())
        data = success_event.to_dict()
        reconstructed = ShadowInferenceEvent.from_dict(data)
        self.assertEqual(reconstructed.event_id, "EVT-001")
        self.assertEqual(reconstructed.fraud_risk_score, 0.45)
        self.assertEqual(reconstructed.live_verdict, "APPROVED")

        # Disabled event: score must be None even if supplied in constructor
        disabled_event = ShadowInferenceEvent(
            event_id="EVT-002",
            timestamp_ms=1792050734000,
            contract_version="1.0.0",
            schema_version="2.0.0",
            transaction_id="TX-1002",
            model_id="none",
            model_version="none",
            inference_status=InferenceStatus.DISABLED,
            fraud_risk_score=0.88, # Illegal score
            failure_category="ERR_SHADOW_MODE_DISABLED",
        )
        self.assertFalse(disabled_event.is_prediction_available())
        self.assertIsNone(disabled_event.fraud_risk_score)
        self.assertIsNone(disabled_event.calibrated_probability)

    def test_privacy_preservation(self):
        """Ensures sensitive financial and customer attributes are strictly omitted from event schema."""
        event = ShadowInferenceEvent(
            event_id=str(uuid.uuid4()),
            timestamp_ms=1792050734000,
            contract_version="1.0.0",
            schema_version="2.0.0",
            transaction_id="TX-1003",
            model_id="sentinel-gbdt",
            model_version="1.0.0",
            inference_status=InferenceStatus.SUCCESS,
            fraud_risk_score=0.15,
            live_verdict="APPROVED",
            live_risk_score=10,
        )
        data = event.to_dict()
        sensitive_keys = ["card_number", "pan", "cvv", "password", "secret", "ip_address", "customer_name", "user_full_name"]
        for key in sensitive_keys:
            self.assertNotIn(key, data, f"Sensitive key '{key}' found in ShadowInferenceEvent!")

    def test_metrics_counter_accuracy(self):
        """Verifies accuracy of shadow telemetry counters across all lifecycle events."""
        metrics = ShadowMetrics()
        metrics.record_request()
        metrics.record_request()
        metrics.record_request()
        metrics.record_request()
        metrics.record_success()
        metrics.record_model_unavailable()
        metrics.record_timeout()
        metrics.record_kill_switch_triggered()

        counts = metrics.to_dict()
        self.assertEqual(counts["total_shadow_requests"], 4)
        self.assertEqual(counts["successful_predictions"], 1)
        self.assertEqual(counts["model_unavailable_count"], 1)
        self.assertEqual(counts["timeout_count"], 1)
        self.assertEqual(counts["kill_switch_triggered_count"], 1)
        self.assertEqual(counts["disabled_or_skipped_count"], 0)
        self.assertEqual(counts["backend_error_count"], 0)

    def test_divergence_comparison_engine(self):
        """Verifies calculation of divergence matrix without error attribution."""
        events = [
            # Both approve
            ShadowInferenceEvent("E1", 1000, "1.0", "2.0", "T1", "m", "1", InferenceStatus.SUCCESS, 0.10, live_verdict="APPROVED"),
            # Both flag
            ShadowInferenceEvent("E2", 1000, "1.0", "2.0", "T2", "m", "1", InferenceStatus.SUCCESS, 0.85, live_verdict="AUTO_BLOCKED"),
            # Model flags, rule approves
            ShadowInferenceEvent("E3", 1000, "1.0", "2.0", "T3", "m", "1", InferenceStatus.SUCCESS, 0.70, live_verdict="APPROVED"),
            # Rule flags, model approves
            ShadowInferenceEvent("E4", 1000, "1.0", "2.0", "T4", "m", "1", InferenceStatus.SUCCESS, 0.20, live_verdict="CHALLENGE_3DS"),
            # Skipped event (no score)
            ShadowInferenceEvent("E5", 1000, "1.0", "2.0", "T5", "m", "1", InferenceStatus.DISABLED, None, live_verdict="APPROVED"),
        ]

        summary = ShadowComparisonEngine.compare_distributions(events, shadow_alert_threshold=0.55)
        self.assertEqual(summary["total_compared"], 5)
        self.assertEqual(summary["both_approved"], 1)
        self.assertEqual(summary["both_flagged"], 1)
        self.assertEqual(summary["model_flags_rule_approves"], 1)
        self.assertEqual(summary["rule_flags_model_approves"], 1)
        self.assertEqual(summary["model_unavailable_or_skipped"], 1)
        # 2 disagreements out of 4 scoreable = 0.50 (50.0%)
        self.assertEqual(summary["divergence_rate"], 0.5)

    def test_guardrail_against_unverified_metrics(self):
        """Verifies that supervised metrics cannot be computed without verified ground truth."""
        with self.assertRaises(ValueError) as ctx:
            ShadowComparisonEngine.assert_verified_ground_truth_required(has_independent_verified_labels=False)
        self.assertIn("UNVERIFIED EVALUATION BLOCKED", str(ctx.exception))

        # Should not raise when labels are verified
        try:
            ShadowComparisonEngine.assert_verified_ground_truth_required(has_independent_verified_labels=True)
        except ValueError:
            self.fail("assert_verified_ground_truth_required raised ValueError unexpectedly!")


if __name__ == "__main__":
    unittest.main()
