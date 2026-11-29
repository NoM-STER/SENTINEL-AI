"""
Unit tests for Sentinel-Native ML Inference Contract and Schema Validation Engine.
Verifies contract constants, payload validation, non-finite input rejection,
and response score safety invariants.
"""

import math
import unittest
import uuid

from src.features.native_features import NATIVE_FEATURE_NAMES
from src.inference.contract import (
    NativeInferenceContract,
    InferenceStatus,
    NativeInferenceRequest,
    NativeInferenceResponse,
    validate_request_payload,
    validate_response_payload,
)


class TestNativeInferenceContract(unittest.TestCase):

    def setUp(self):
        self.valid_request_dict = {
            "contract_version": "1.0.0",
            "request_id": str(uuid.uuid4()),
            "transaction_id": "TX-PY-9901",
            "feature_timestamp_ms": 1792050734000,
            "schema_version": "2.0.0",
            "features": [
                185.50,  # amount
                1.45,    # amount_zscore
                2.0,     # tx_velocity_60s
                0.0,     # is_vpn_tor
                1.0,     # device_trust_match
                0.0,     # impossible_travel_flag
                1.0,     # card_network_code
                14.0,    # utc_hour_of_day
                3.0,     # utc_day_of_week
            ],
        }

    def test_contract_constants(self):
        """Validates contract version, schema version, and feature count."""
        self.assertEqual(NativeInferenceContract.CONTRACT_VERSION, "1.0.0")
        self.assertEqual(NativeInferenceContract.SCHEMA_VERSION, "2.0.0")
        self.assertEqual(NativeInferenceContract.SCHEMA_NAME, "sentinel_native_features")
        self.assertEqual(NativeInferenceContract.FEATURE_COUNT, 9)
        self.assertEqual(NativeInferenceContract.FEATURE_NAMES, NATIVE_FEATURE_NAMES)

    def test_valid_request_validation(self):
        """Ensures a structurally sound request passes validation."""
        valid, err_code, err_msg = validate_request_payload(self.valid_request_dict)
        self.assertTrue(valid)
        self.assertIsNone(err_code)
        self.assertIsNone(err_msg)

        req = NativeInferenceRequest.from_dict(self.valid_request_dict)
        self.assertEqual(req.contract_version, "1.0.0")
        self.assertEqual(len(req.features), 9)
        self.assertEqual(req.to_dict()["transaction_id"], "TX-PY-9901")

    def test_contract_version_mismatch(self):
        """Verifies rejection of unsupported contract versions."""
        payload = dict(self.valid_request_dict)
        payload["contract_version"] = "99.0.0"
        valid, err_code, err_msg = validate_request_payload(payload)
        self.assertFalse(valid)
        self.assertEqual(err_code, NativeInferenceContract.ERR_CONTRACT_VERSION_MISMATCH)
        self.assertIn("Unsupported contract version", err_msg)

    def test_schema_version_mismatch(self):
        """Verifies rejection of unsupported feature schema versions."""
        payload = dict(self.valid_request_dict)
        payload["schema_version"] = "schema-unknown"
        valid, err_code, err_msg = validate_request_payload(payload)
        self.assertFalse(valid)
        self.assertEqual(err_code, NativeInferenceContract.ERR_SCHEMA_VERSION_MISMATCH)

    def test_invalid_feature_length(self):
        """Verifies rejection of feature vectors with != 9 features."""
        payload = dict(self.valid_request_dict)
        payload["features"] = [100.0, 0.0, 1.0] # 3 features instead of 9
        valid, err_code, err_msg = validate_request_payload(payload)
        self.assertFalse(valid)
        self.assertEqual(err_code, NativeInferenceContract.ERR_INVALID_FEATURE_COUNT)

    def test_non_finite_input_rejection(self):
        """Verifies strict rejection of NaN, +Inf, -Inf in features."""
        for bad_val in [float("nan"), float("inf"), float("-inf")]:
            payload = dict(self.valid_request_dict)
            payload["features"] = list(self.valid_request_dict["features"])
            payload["features"][0] = bad_val
            valid, err_code, err_msg = validate_request_payload(payload)
            self.assertFalse(valid, f"Failed to reject bad value: {bad_val}")
            self.assertEqual(err_code, NativeInferenceContract.ERR_NON_FINITE_INPUT)

    def test_feature_range_bounds_rejection(self):
        """Verifies rejection of features exceeding contractual domain bounds."""
        # Non-positive amount
        payload = dict(self.valid_request_dict)
        payload["features"] = list(self.valid_request_dict["features"])
        payload["features"][0] = 0.0
        valid, err_code, err_msg = validate_request_payload(payload)
        self.assertFalse(valid)
        self.assertEqual(err_code, NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS)

        # Discrete value violation
        payload["features"] = list(self.valid_request_dict["features"])
        payload["features"][4] = 2.5 # device_trust_match must be in {-1.0, 0.0, 1.0}
        valid, err_code, err_msg = validate_request_payload(payload)
        self.assertFalse(valid)
        self.assertEqual(err_code, NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS)

    def test_valid_response_validation(self):
        """Verifies validation of successful model inference responses."""
        resp = NativeInferenceResponse(
            contract_version="1.0.0",
            request_id=self.valid_request_dict["request_id"],
            model_id="sentinel-native-gbdt",
            model_version="1.0.0",
            status=InferenceStatus.SUCCESS,
            fraud_risk_score=0.42,
            calibrated_probability=0.035,
            latency_ms=1.25,
        )
        resp_dict = resp.to_dict()
        valid, err_code, err_msg = validate_response_payload(resp_dict, expected_request_id=resp.request_id)
        self.assertTrue(valid)
        self.assertIsNone(err_code)

    def test_score_safety_on_failure(self):
        """Guarantees that a failed or disabled inference never has a score."""
        resp = NativeInferenceResponse(
            contract_version="1.0.0",
            request_id="REQ-001",
            model_id="sentinel-model",
            model_version="1.0.0",
            status=InferenceStatus.TIMEOUT,
            fraud_risk_score=0.75, # Should be automatically stripped by post_init
            error_code=NativeInferenceContract.ERR_TIMEOUT,
            error_message="Inference timed out",
        )
        self.assertIsNone(resp.fraud_risk_score)

        # Also verify raw dict validator catches fabricated score on error
        fabricated_dict = {
            "contract_version": "1.0.0",
            "request_id": "REQ-002",
            "model_id": "sentinel-model",
            "model_version": "1.0.0",
            "status": "TIMEOUT",
            "fraud_risk_score": 0.85, # Illegal score on non-SUCCESS status
        }
        valid, err_code, err_msg = validate_response_payload(fabricated_dict)
        self.assertFalse(valid)
        self.assertEqual(err_code, NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT)
        self.assertIn("Score safety violation", err_msg)

    def test_correlation_id_consistency(self):
        """Verifies correlation ID mismatch detection."""
        resp_dict = {
            "contract_version": "1.0.0",
            "request_id": "REQ-DIFFERENT",
            "model_id": "sentinel-model",
            "model_version": "1.0.0",
            "status": "SUCCESS",
            "fraud_risk_score": 0.10,
        }
        valid, err_code, err_msg = validate_response_payload(resp_dict, expected_request_id="REQ-ORIGINAL")
        self.assertFalse(valid)
        self.assertEqual(err_code, NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT)
        self.assertIn("Correlation ID mismatch", err_msg)


if __name__ == "__main__":
    unittest.main()
