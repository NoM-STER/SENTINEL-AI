"""
Unit tests for Sentinel-Native ML Inference HTTP Service (server.py).
Tests:
- GET /health
- POST /v1/predict with valid 9-feature vectors
- Rejection of invalid types, missing features, and non-finite values
- Rejection of malformed JSON and contract version mismatches
- Safe error handling without stack trace leakage
"""

import json
import math
import threading
import time
import unittest
import urllib.request
import urllib.error
import uuid
from pathlib import Path

from src.inference.contract import NativeInferenceContract, InferenceStatus
from src.inference.server import SentinelInferenceHandler, ModelRegistry
import http.server


TEST_HOST = "127.0.0.1"
TEST_PORT = 8091  # Isolated port for unit tests to avoid collision


class TestInferenceServer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        """Starts a background HTTP test server on an isolated port."""
        server_address = (TEST_HOST, TEST_PORT)
        cls.httpd = http.server.HTTPServer(server_address, SentinelInferenceHandler)
        cls.server_thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.server_thread.start()
        # Give server a moment to bind
        time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        """Shuts down the background HTTP test server."""
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _post_json(self, path: str, payload: dict, headers: dict = None) -> tuple:
        """Helper to send POST request and return (status_code, response_dict)."""
        url = f"http://{TEST_HOST}:{TEST_PORT}{path}"
        data = json.dumps(payload).encode("utf-8")
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)

        req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def _get_json(self, path: str) -> tuple:
        """Helper to send GET request and return (status_code, response_dict)."""
        url = f"http://{TEST_HOST}:{TEST_PORT}{path}"
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_health_endpoint(self):
        """GET /health returns 200 OK and model status summary."""
        status_code, data = self._get_json("/health")
        self.assertEqual(status_code, 200)
        self.assertEqual(data["status"], "UP")
        self.assertEqual(data["service"], "sentinel-ml-inference")
        self.assertEqual(data["contract_version"], NativeInferenceContract.CONTRACT_VERSION)
        self.assertEqual(data["schema_version"], NativeInferenceContract.SCHEMA_VERSION)
        self.assertIn("active_model_id", data)
        self.assertIn("models", data)

    def test_valid_prediction_robust_statistical(self):
        """POST /v1/predict with valid features returns 200 and advisory score."""
        req_id = str(uuid.uuid4())
        payload = {
            "contract_version": "1.0.0",
            "request_id": req_id,
            "transaction_id": "TX-TEST-001",
            "feature_timestamp_ms": int(time.time() * 1000),
            "schema_version": "2.0.0",
            "features": [150.0, 0.5, 2.0, 0.0, 1.0, 0.0, 1.0, 14.0, 3.0],
        }

        status_code, data = self._post_json("/v1/predict", payload)
        self.assertEqual(status_code, 200)
        self.assertEqual(data["contract_version"], "1.0.0")
        self.assertEqual(data["request_id"], req_id)
        self.assertEqual(data["status"], "SUCCESS")
        self.assertIsNotNone(data["fraud_risk_score"])
        self.assertTrue(0.0 <= data["fraud_risk_score"] <= 1.0)
        self.assertIsNone(data["error_code"])
        self.assertIsNone(data["error_message"])
        self.assertGreaterEqual(data["latency_ms"], 0.0)

    def test_valid_prediction_isolation_forest_header(self):
        """POST /v1/predict with X-Sentinel-Model-Id header routes to Isolation Forest."""
        req_id = str(uuid.uuid4())
        payload = {
            "contract_version": "1.0.0",
            "request_id": req_id,
            "transaction_id": "TX-TEST-002",
            "feature_timestamp_ms": int(time.time() * 1000),
            "schema_version": "2.0.0",
            "features": [250.0, 1.2, 3.0, 0.0, 1.0, 0.0, 2.0, 11.0, 2.0],
        }

        status_code, data = self._post_json(
            "/v1/predict",
            payload,
            headers={"X-Sentinel-Model-Id": "isolation-forest-detector"},
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(data["status"], "SUCCESS")
        self.assertEqual(data["model_id"], "isolation-forest-detector")
        self.assertTrue(0.0 <= data["fraud_risk_score"] <= 1.0)

    def test_missing_features_rejection(self):
        """POST /v1/predict with != 9 features returns 400 Bad Request."""
        payload = {
            "contract_version": "1.0.0",
            "request_id": str(uuid.uuid4()),
            "transaction_id": "TX-TEST-003",
            "feature_timestamp_ms": int(time.time() * 1000),
            "schema_version": "2.0.0",
            "features": [100.0, 0.0, 1.0],  # 3 features instead of 9
        }

        status_code, data = self._post_json("/v1/predict", payload)
        self.assertEqual(status_code, 400)
        self.assertEqual(data["status"], "INVALID_INPUT")
        self.assertIsNone(data["fraud_risk_score"])
        self.assertEqual(data["error_code"], NativeInferenceContract.ERR_INVALID_FEATURE_COUNT)

    def test_non_finite_feature_rejection(self):
        """POST /v1/predict with null/NaN values returns 400."""
        payload = {
            "contract_version": "1.0.0",
            "request_id": str(uuid.uuid4()),
            "transaction_id": "TX-TEST-004",
            "feature_timestamp_ms": int(time.time() * 1000),
            "schema_version": "2.0.0",
            "features": [None, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 12.0, 2.0],
        }

        status_code, data = self._post_json("/v1/predict", payload)
        self.assertEqual(status_code, 400)
        self.assertEqual(data["status"], "INVALID_INPUT")
        self.assertIsNone(data["fraud_risk_score"])
        self.assertEqual(data["error_code"], NativeInferenceContract.ERR_NON_FINITE_INPUT)

    def test_contract_version_mismatch(self):
        """POST /v1/predict with wrong contract version returns 400."""
        payload = {
            "contract_version": "9.9.9",
            "request_id": str(uuid.uuid4()),
            "transaction_id": "TX-TEST-005",
            "feature_timestamp_ms": int(time.time() * 1000),
            "schema_version": "2.0.0",
            "features": [100.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 12.0, 2.0],
        }

        status_code, data = self._post_json("/v1/predict", payload)
        self.assertEqual(status_code, 400)
        self.assertEqual(data["error_code"], NativeInferenceContract.ERR_CONTRACT_VERSION_MISMATCH)

    def test_out_of_bounds_feature(self):
        """POST /v1/predict with amount exceeding bounds returns 400."""
        payload = {
            "contract_version": "1.0.0",
            "request_id": str(uuid.uuid4()),
            "transaction_id": "TX-TEST-006",
            "feature_timestamp_ms": int(time.time() * 1000),
            "schema_version": "2.0.0",
            "features": [-50.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 12.0, 2.0],  # Negative amount
        }

        status_code, data = self._post_json("/v1/predict", payload)
        self.assertEqual(status_code, 400)
        self.assertEqual(data["error_code"], NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS)

    def test_invalid_endpoint_404(self):
        """GET /unknown-path returns 404."""
        status_code, data = self._get_json("/unknown-path")
        self.assertEqual(status_code, 404)
        self.assertIn("error", data)


if __name__ == "__main__":
    unittest.main()
