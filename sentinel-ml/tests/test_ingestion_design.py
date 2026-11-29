"""
Unit tests for Phase 8 Verified Label Ingestion & Dataset Export Design:
- Validates configs/dataset_export_spec.yaml syntax and structural completeness
- Validates label sources and priorities
- Validates deterministic transaction matching rules and composite fallback thresholds
- Validates label state machine semantics and training eligibility
- Validates dual-sided sampling policy and weighting parameters
- Validates payment rail maturation horizons
- Validates exported feature schema matches Sentinel-Native 9-feature contract
- Validates quality checks and pre-export gates
"""

import unittest
from pathlib import Path
import yaml

from src.features.native_features import NATIVE_FEATURE_NAMES


class TestIngestionDesignSpecification(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        spec_path = Path("configs/dataset_export_spec.yaml")
        if not spec_path.exists():
            spec_path = Path(__file__).resolve().parents[1] / "configs" / "dataset_export_spec.yaml"

        cls.assertTrue(cls, spec_path.exists(), f"Specification file not found at {spec_path}")
        with open(spec_path, "r", encoding="utf-8") as f:
            cls.spec = yaml.safe_load(f)

    def test_top_level_structure(self):
        """Verify all major top-level sections exist in the specification."""
        required_sections = [
            "version",
            "spec_name",
            "label_sources",
            "matching_rules",
            "label_states",
            "sampling_policy",
            "maturation_horizons_days",
            "export_format",
            "export_fields",
            "quality_checks",
        ]
        for section in required_sections:
            self.assertIn(section, self.spec, f"Missing section: {section}")

    def test_label_sources(self):
        """Verify tier 1 chargebacks and tier 2 audits are properly specified."""
        sources = self.spec["label_sources"]
        self.assertIn("tier_1_chargebacks", sources)
        self.assertIn("tier_2_audits", sources)

        # Check for TC40 and SAFE illustrative sources
        tier1_ids = {s["source_id"] for s in sources["tier_1_chargebacks"]}
        self.assertIn("visa_tc40", tier1_ids)
        self.assertIn("mastercard_safe", tier1_ids)

    def test_matching_rules(self):
        """Verify matching hierarchy includes exact keys and composite fallback with tolerance."""
        rules = self.spec["matching_rules"]
        self.assertIn("exact_keys", rules)
        self.assertGreaterEqual(len(rules["exact_keys"]), 2)
        self.assertIn("acquirer_reference_number", rules["exact_keys"])

        composite = rules["composite_fallback"]
        self.assertTrue(composite["enabled"])
        self.assertIn("card_token_hash", composite["required_match_fields"])
        self.assertIn("amount_cents", composite["required_match_fields"])
        self.assertEqual(composite["timestamp_tolerance_seconds"], 300)

        self.assertEqual(rules["ambiguous_match_policy"], "ROUTE_TO_MANUAL_RESOLUTION_QUEUE")
        self.assertEqual(rules["unmatched_policy"], "REMAIN_UNRESOLVED_NEVER_ASSUME_LEGITIMATE")

    def test_label_states_completeness(self):
        """Verify all 7 lifecycle states are defined with correct training eligibility."""
        states = self.spec["label_states"]
        state_dict = {s["state_id"]: s for s in states}

        expected_states = [
            "UNMATURED",
            "MATURING",
            "CONFIRMED_LEGITIMATE",
            "DISPUTED_PENDING",
            "CONFIRMED_FRAUD",
            "UNRESOLVED_INSUFFICIENT_EVIDENCE",
            "DISPUTE_REVERSED",
        ]
        for state_name in expected_states:
            self.assertIn(state_name, state_dict)
            self.assertIn("eligible_for_training", state_dict[state_name])

        # State training eligibility rules
        self.assertFalse(state_dict["UNMATURED"]["eligible_for_training"])
        self.assertFalse(state_dict["MATURING"]["eligible_for_training"])
        self.assertFalse(state_dict["DISPUTED_PENDING"]["eligible_for_training"])
        self.assertFalse(state_dict["UNRESOLVED_INSUFFICIENT_EVIDENCE"]["eligible_for_training"])

        self.assertTrue(state_dict["CONFIRMED_LEGITIMATE"]["eligible_for_training"])
        self.assertEqual(state_dict["CONFIRMED_LEGITIMATE"]["numeric_label"], 0)

        self.assertTrue(state_dict["CONFIRMED_FRAUD"]["eligible_for_training"])
        self.assertEqual(state_dict["CONFIRMED_FRAUD"]["numeric_label"], 1)

    def test_sampling_policy(self):
        """Verify approved random audit sampling rate and inverse probability weighting."""
        sampling = self.spec["sampling_policy"]
        audit_stream = sampling["random_audit_stream"]

        self.assertEqual(audit_stream["target_traffic"], "APPROVED")
        self.assertGreaterEqual(audit_stream["base_sampling_probability"], 0.005)
        self.assertLessEqual(audit_stream["base_sampling_probability"], 0.05)
        self.assertEqual(sampling["sample_weighting_method"], "inverse_probability_weighting")

    def test_maturation_horizons(self):
        """Verify payment rail maturation horizons vary realistically between rails."""
        horizons = self.spec["maturation_horizons_days"]

        # E-commerce CNP should have 90-120 days
        self.assertGreaterEqual(horizons["credit_card_not_present_ecommerce"], 90)

        # Wire transfer should have fast settlement (<= 7 days)
        self.assertLessEqual(horizons["domestic_wire_transfer"], 5)
        self.assertLessEqual(horizons["international_wire_swift"], 7)

        # Default conservative horizon
        self.assertEqual(horizons["conservative_default"], 90)

    def test_exported_features_match_native_contract(self):
        """Verify exported features exactly match the 9 Sentinel-Native features."""
        export_fields = self.spec["export_fields"]
        exported_feat_names = [f["name"] for f in export_fields["features"]]

        self.assertEqual(len(exported_feat_names), 9)
        self.assertEqual(exported_feat_names, NATIVE_FEATURE_NAMES)

    def test_pre_export_quality_checks(self):
        """Verify quality checks enforce zero missing cells and chronological splitting."""
        qc = self.spec["quality_checks"]
        self.assertEqual(qc["max_missing_feature_cells_pct"], 0.0)
        self.assertGreaterEqual(qc["min_positive_fraud_count"], 1000)
        self.assertGreaterEqual(qc["min_partition_fraud_count"], 300)
        self.assertTrue(qc["prohibit_post_outcome_fields"])
        self.assertTrue(qc["enforce_strict_temporal_split"])


if __name__ == "__main__":
    unittest.main()
