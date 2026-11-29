"""
Unit tests for Phase 7 Dataset Discovery & Admission Matrix:
- Verifies JSON structure and schema validity of artifacts/dataset_admission_matrix.json
- Verifies all 6 evaluated candidate datasets are present with required metadata
- Verifies all 9 Sentinel-Native features are accounted for in every candidate's matrix
- Verifies all 7 admission gates are formally evaluated with reasons
- Verifies executive recommendations are populated with clear determinations
"""

import json
import unittest
from pathlib import Path

from src.features.native_features import NATIVE_FEATURE_NAMES


class TestDatasetAdmissionMatrix(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        matrix_path = Path("artifacts/dataset_admission_matrix.json")
        if not matrix_path.exists():
            # Support invocation from different directory contexts
            matrix_path = Path(__file__).resolve().parents[1] / "artifacts" / "dataset_admission_matrix.json"
        
        with open(matrix_path, "r", encoding="utf-8") as f:
            cls.matrix = json.load(f)

    def test_top_level_metadata(self):
        """Verify assessment metadata exists and specifies governing checklists."""
        meta = self.matrix.get("assessment_metadata", {})
        self.assertIn("assessment_date", meta)
        self.assertIn("governing_checklist", meta)
        self.assertIn("native_feature_contract", meta)
        self.assertEqual(meta["governing_checklist"], "docs/DATASET_ADMISSION_CHECKLIST.md")

    def test_candidate_dataset_count_and_keys(self):
        """Verify at least 6 candidate datasets are evaluated with required attributes."""
        candidates = self.matrix.get("candidate_datasets", [])
        self.assertGreaterEqual(len(candidates), 6)

        expected_ids = {
            "ieee_cis_fraud",
            "ulb_cc_fraud",
            "sparkov_synthetic_cc",
            "paysim_mobile_money",
            "feedzai_baf",
            "fraudecom_fdb",
        }
        found_ids = {c["dataset_id"] for c in candidates}
        self.assertTrue(expected_ids.issubset(found_ids))

        for cand in candidates:
            self.assertIn("dataset_name", cand)
            self.assertIn("official_source_url", cand)
            self.assertIn("provenance", cand)
            self.assertIn("is_synthetic", cand)
            self.assertIn("license", cand)
            self.assertIn("total_records", cand)
            self.assertIn("fraud_prevalence_pct", cand)
            self.assertIn("target_label_definition", cand)
            self.assertIn("chronological_split_supported", cand)

    def test_feature_compatibility_matrix_covers_all_native_features(self):
        """Verify every candidate dataset evaluates all 9 Sentinel-Native features."""
        candidates = self.matrix.get("candidate_datasets", [])
        valid_classifications = {
            "directly_available",
            "derivable_without_fabrication",
            "available_under_assumptions",
            "unavailable",
        }

        for cand in candidates:
            feat_matrix = cand.get("feature_compatibility_matrix", {})
            for feat_name in NATIVE_FEATURE_NAMES:
                self.assertIn(feat_name, feat_matrix, f"Dataset {cand['dataset_id']} missing feature {feat_name}")
                entry = feat_matrix[feat_name]
                self.assertIn("classification", entry)
                self.assertIn(entry["classification"], valid_classifications)
                self.assertIn("notes", entry)

    def test_gatekeeper_evaluation_covers_all_seven_gates(self):
        """Verify every candidate dataset evaluates all 7 gates defined in DATASET_ADMISSION_CHECKLIST.md."""
        candidates = self.matrix.get("candidate_datasets", [])
        expected_gates = [
            "gate_1_provenance_license",
            "gate_2_ground_truth",
            "gate_3_native_feature_compatibility",
            "gate_4_completeness_distribution",
            "gate_5_deduplication_causality",
            "gate_6_selection_bias_maturation",
            "gate_7_chronological_split",
        ]
        valid_statuses = {"ADMITTED", "QUARANTINED", "REJECTED", "CONDITIONAL_SIMULATION"}

        for cand in candidates:
            gate_eval = cand.get("gatekeeper_evaluation", {})
            for gate in expected_gates:
                self.assertIn(gate, gate_eval, f"Dataset {cand['dataset_id']} missing {gate}")
                self.assertIsInstance(gate_eval[gate]["passed"], bool)
                self.assertIsInstance(gate_eval[gate]["reason"], str)

            self.assertIn(gate_eval["admission_status"], valid_statuses)
            self.assertIn("primary_blocker", gate_eval)

    def test_executive_recommendations_populated(self):
        """Verify executive recommendations articulate benchmark and native model determinations."""
        recs = self.matrix.get("comparative_ranking_and_recommendations", {})
        self.assertIn("best_supervised_research_benchmark", recs)
        self.assertIn("best_sentinel_native_candidate", recs)
        self.assertIn("cross_dataset_comparison_feasibility", recs)
        self.assertIn("recommended_next_step", recs)

        # Confirm scientific honesty finding that NO public dataset is admitted for native training
        self.assertEqual(recs["best_sentinel_native_candidate"]["dataset_id"], "NONE_ADMITTED")
        self.assertFalse(recs["cross_dataset_comparison_feasibility"]["is_feasible"])


if __name__ == "__main__":
    unittest.main()
