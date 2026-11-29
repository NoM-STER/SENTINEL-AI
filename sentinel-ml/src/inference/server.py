"""
SENTINEL AI ML — Sentinel-Native ML Inference Microservice
Phase 25: Local ML Microservice & Advisory UI Integration

Exposes HTTP endpoints on 127.0.0.1:8000 using Python standard library http.server:
- GET  /health: Health check and model inventory
- POST /v1/predict: Contract-validated native anomaly scoring
- GET  /v1/models: Detailed model registry and threshold metadata

Strict Architectural Principles:
1. Standard Library HTTP: Zero third-party web framework dependencies.
2. Contract Enforced: Validates requests against NativeInferenceContract (v1.0.0, Schema v2.0.0, 9 features).
3. Dual-Model Loading: Loads RobustStatisticalAnomalyDetector (default) and IsolationForestAnomalyDetector.
4. Privacy & Safety: Never logs sensitive card/account data; never leaks stack traces to HTTP clients.
5. Score Safety: Non-success statuses strictly return null risk scores.
"""

import http.server
import json
import logging
import math
import os
import sys
import time
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

import numpy as np

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.inference.contract import (
    NativeInferenceContract,
    InferenceStatus,
    NativeInferenceRequest,
    NativeInferenceResponse,
    validate_request_payload,
)
from src.models.train_anomaly_baselines import (
    RobustStatisticalAnomalyDetector,
    IsolationForestAnomalyDetector,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [InferenceServer] %(message)s",
)
logger = logging.getLogger("InferenceServer")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MAX_CONTENT_LENGTH = 65536  # 64 KB maximum request body


class ModelRegistry:
    """Manages loaded anomaly models, validation thresholds, and scoring logic."""

    def __init__(self, artifacts_dir: Optional[Path] = None):
        self.artifacts_dir = artifacts_dir or (PROJECT_ROOT / "artifacts")
        self.robust_detector: Optional[RobustStatisticalAnomalyDetector] = None
        self.isolation_forest: Optional[IsolationForestAnomalyDetector] = None
        self.active_model_id = "robust-statistical-detector"
        self.active_model_version = "1.0.0"
        self._load_models()

    def _load_models(self) -> None:
        """Loads available anomaly detection artifacts from disk."""
        stat_path = self.artifacts_dir / "robust_statistical_detector.json"
        if stat_path.exists():
            try:
                self.robust_detector = RobustStatisticalAnomalyDetector.load(str(stat_path))
                logger.info(
                    f"Loaded RobustStatisticalAnomalyDetector from {stat_path} "
                    f"(Threshold: {self.robust_detector.operating_threshold})"
                )
            except Exception as e:
                logger.error(f"Failed to load RobustStatisticalAnomalyDetector: {e}")
                self.robust_detector = None
        else:
            logger.warning(f"Robust statistical artifact not found at {stat_path}")

        if_path = self.artifacts_dir / "isolation_forest_detector.joblib"
        if if_path.exists():
            try:
                self.isolation_forest = IsolationForestAnomalyDetector.load(str(if_path))
                logger.info(
                    f"Loaded IsolationForestAnomalyDetector from {if_path} "
                    f"(Threshold: {self.isolation_forest.operating_threshold})"
                )
            except Exception as e:
                logger.error(f"Failed to load IsolationForestAnomalyDetector: {e}")
                self.isolation_forest = None
        else:
            logger.warning(f"Isolation Forest artifact not found at {if_path}")

        if self.robust_detector is not None:
            self.active_model_id = "robust-statistical-detector"
        elif self.isolation_forest is not None:
            self.active_model_id = "isolation-forest-detector"
        else:
            self.active_model_id = "none"

    def is_available(self) -> bool:
        return self.robust_detector is not None or self.isolation_forest is not None

    def get_status_summary(self) -> Dict[str, Any]:
        return {
            "status": "UP" if self.is_available() else "MODEL_UNAVAILABLE",
            "service": "sentinel-ml-inference",
            "contract_version": NativeInferenceContract.CONTRACT_VERSION,
            "schema_version": NativeInferenceContract.SCHEMA_VERSION,
            "active_model_id": self.active_model_id,
            "active_model_version": self.active_model_version,
            "models": {
                "robust_statistical": {
                    "available": self.robust_detector is not None,
                    "model_id": "robust-statistical-detector",
                    "version": "1.0.0",
                    "threshold": self.robust_detector.operating_threshold if self.robust_detector else None,
                },
                "isolation_forest": {
                    "available": self.isolation_forest is not None,
                    "model_id": "isolation-forest-detector",
                    "version": "1.0.0",
                    "threshold": self.isolation_forest.operating_threshold if self.isolation_forest else None,
                },
            },
            "timestamp_ms": int(time.time() * 1000),
        }

    def score(self, features: list, requested_model_id: Optional[str] = None) -> Tuple[float, float, str, str]:
        """
        Executes scoring for a validated 9-feature list.
        Returns: (raw_score, advisory_risk_score, model_id, model_version)
        """
        model_choice = requested_model_id or self.active_model_id
        x_arr = np.asarray([features], dtype=np.float32)

        if model_choice == "isolation-forest-detector" and self.isolation_forest is not None:
            raw_score = float(self.isolation_forest.score_samples(x_arr)[0])
            thresh = float(self.isolation_forest.operating_threshold or 0.5614)
            # Sigmoid scaling centered at operating threshold
            # Normal scores ~0.45, threshold ~0.56. Scale factor 0.05
            z = (raw_score - thresh) / 0.05
            risk_score = 1.0 / (1.0 + math.exp(-z))
            return raw_score, max(0.0001, min(0.9999, risk_score)), "isolation-forest-detector", "1.0.0"

        elif self.robust_detector is not None:
            raw_score = float(self.robust_detector.score_samples(x_arr)[0])
            thresh = float(self.robust_detector.operating_threshold or 7.5248)
            # Sigmoid scaling centered at 1% operating threshold (7.525)
            # Normal scores ~4.61 (mapped to ~0.19), threshold 7.525 (mapped to 0.50), high outliers >15 (mapped to >0.97)
            scale = 2.0
            z = (raw_score - thresh) / scale
            risk_score = 1.0 / (1.0 + math.exp(-z))
            return raw_score, max(0.0001, min(0.9999, risk_score)), "robust-statistical-detector", "1.0.0"

        elif self.isolation_forest is not None:
            # Fallback to Isolation Forest
            raw_score = float(self.isolation_forest.score_samples(x_arr)[0])
            thresh = float(self.isolation_forest.operating_threshold or 0.5614)
            z = (raw_score - thresh) / 0.05
            risk_score = 1.0 / (1.0 + math.exp(-z))
            return raw_score, max(0.0001, min(0.9999, risk_score)), "isolation-forest-detector", "1.0.0"

        else:
            raise RuntimeError("No anomaly detection model is available for scoring.")


# Global registry instance
REGISTRY = ModelRegistry()


class SentinelInferenceHandler(http.server.BaseHTTPRequestHandler):
    """HTTP request handler implementing the Sentinel-Native ML Inference interface."""

    server_version = "SentinelML/1.0.0"

    def log_message(self, format: str, *args) -> None:
        """Route HTTP access logs to standard logger at DEBUG level."""
        logger.debug(f"{self.client_address[0]} - {format % args}")

    def _send_json_response(self, status_code: int, data: Dict[str, Any]) -> None:
        """Sends a JSON response with security and content headers."""
        payload_bytes = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload_bytes)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Sentinel-Contract-Version", NativeInferenceContract.CONTRACT_VERSION)
        self.end_headers()
        self.wfile.write(payload_bytes)

    def do_GET(self) -> None:
        """Handles GET /health and GET /v1/models."""
        start_time = time.perf_counter()
        path = self.path.split("?")[0].rstrip("/")

        if path in ("", "/health"):
            summary = REGISTRY.get_status_summary()
            status_code = 200 if REGISTRY.is_available() else 503
            self._send_json_response(status_code, summary)
            return

        if path == "/v1/models":
            summary = REGISTRY.get_status_summary()
            self._send_json_response(200, summary)
            return

        self._send_json_response(
            404,
            {
                "error": "Not Found",
                "message": f"Endpoint not recognized: {self.path}",
                "valid_endpoints": ["GET /health", "POST /v1/predict", "GET /v1/models"],
            },
        )

    def do_POST(self) -> None:
        """Handles POST /v1/predict."""
        start_time = time.perf_counter()
        path = self.path.split("?")[0].rstrip("/")

        if path not in ("/v1/predict", "/predict"):
            self._send_json_response(
                404,
                {
                    "error": "Not Found",
                    "message": f"Endpoint not recognized: {self.path}",
                    "valid_endpoints": ["GET /health", "POST /v1/predict"],
                },
            )
            return

        # 1. Content-Length check
        content_length_hdr = self.headers.get("Content-Length")
        if not content_length_hdr:
            self._send_json_response(
                400,
                {
                    "contract_version": NativeInferenceContract.CONTRACT_VERSION,
                    "request_id": "UNKNOWN",
                    "model_id": REGISTRY.active_model_id,
                    "model_version": REGISTRY.active_model_version,
                    "status": InferenceStatus.INVALID_INPUT.value,
                    "fraud_risk_score": None,
                    "calibrated_probability": None,
                    "error_code": NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
                    "error_message": "Missing Content-Length header",
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 3),
                },
            )
            return

        try:
            content_length = int(content_length_hdr)
        except ValueError:
            self._send_json_response(
                400,
                {
                    "contract_version": NativeInferenceContract.CONTRACT_VERSION,
                    "request_id": "UNKNOWN",
                    "model_id": REGISTRY.active_model_id,
                    "model_version": REGISTRY.active_model_version,
                    "status": InferenceStatus.INVALID_INPUT.value,
                    "fraud_risk_score": None,
                    "calibrated_probability": None,
                    "error_code": NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
                    "error_message": "Invalid Content-Length header value",
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 3),
                },
            )
            return

        if content_length > MAX_CONTENT_LENGTH:
            self._send_json_response(
                413,
                {
                    "contract_version": NativeInferenceContract.CONTRACT_VERSION,
                    "request_id": "UNKNOWN",
                    "model_id": REGISTRY.active_model_id,
                    "model_version": REGISTRY.active_model_version,
                    "status": InferenceStatus.INVALID_INPUT.value,
                    "fraud_risk_score": None,
                    "calibrated_probability": None,
                    "error_code": NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
                    "error_message": f"Payload exceeds maximum allowable size ({MAX_CONTENT_LENGTH} bytes)",
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 3),
                },
            )
            return

        # 2. Read and parse JSON body
        try:
            body_bytes = self.rfile.read(content_length)
            body_str = body_bytes.decode("utf-8")
            payload = json.loads(body_str)
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            self._send_json_response(
                400,
                {
                    "contract_version": NativeInferenceContract.CONTRACT_VERSION,
                    "request_id": "UNKNOWN",
                    "model_id": REGISTRY.active_model_id,
                    "model_version": REGISTRY.active_model_version,
                    "status": InferenceStatus.INVALID_INPUT.value,
                    "fraud_risk_score": None,
                    "calibrated_probability": None,
                    "error_code": NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
                    "error_message": "Malformed JSON payload in request body",
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 3),
                },
            )
            return

        # 3. Model availability check
        if not REGISTRY.is_available():
            req_id = payload.get("request_id", "UNKNOWN") if isinstance(payload, dict) else "UNKNOWN"
            self._send_json_response(
                503,
                {
                    "contract_version": NativeInferenceContract.CONTRACT_VERSION,
                    "request_id": str(req_id),
                    "model_id": "none",
                    "model_version": "none",
                    "status": InferenceStatus.MODEL_UNAVAILABLE.value,
                    "fraud_risk_score": None,
                    "calibrated_probability": None,
                    "error_code": NativeInferenceContract.ERR_MODEL_UNAVAILABLE,
                    "error_message": "Native anomaly detection model artifacts are not loaded",
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 3),
                },
            )
            return

        # 4. Validate request against NativeInferenceContract
        is_valid, err_code, err_msg = validate_request_payload(payload)
        req_id = payload.get("request_id", "UNKNOWN") if isinstance(payload, dict) else "UNKNOWN"

        if not is_valid:
            self._send_json_response(
                400,
                {
                    "contract_version": NativeInferenceContract.CONTRACT_VERSION,
                    "request_id": str(req_id),
                    "model_id": REGISTRY.active_model_id,
                    "model_version": REGISTRY.active_model_version,
                    "status": InferenceStatus.INVALID_INPUT.value,
                    "fraud_risk_score": None,
                    "calibrated_probability": None,
                    "error_code": err_code,
                    "error_message": err_msg,
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 3),
                },
            )
            return

        # 5. Execute inference
        requested_model = self.headers.get("X-Sentinel-Model-Id")
        features = payload["features"]

        try:
            raw_score, advisory_risk, model_id, model_version = REGISTRY.score(features, requested_model)
            latency_ms = (time.perf_counter() - start_time) * 1000.0

            response_data = {
                "contract_version": NativeInferenceContract.CONTRACT_VERSION,
                "request_id": str(req_id),
                "model_id": model_id,
                "model_version": model_version,
                "status": InferenceStatus.SUCCESS.value,
                "fraud_risk_score": round(advisory_risk, 4),
                "calibrated_probability": round(advisory_risk, 4),
                "error_code": None,
                "error_message": None,
                "latency_ms": round(latency_ms, 3),
            }

            self._send_json_response(200, response_data)

        except Exception as e:
            logger.error(f"Inference execution failure for request [{req_id}]: {e}")
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            self._send_json_response(
                500,
                {
                    "contract_version": NativeInferenceContract.CONTRACT_VERSION,
                    "request_id": str(req_id),
                    "model_id": REGISTRY.active_model_id,
                    "model_version": REGISTRY.active_model_version,
                    "status": InferenceStatus.INFERENCE_ERROR.value,
                    "fraud_risk_score": None,
                    "calibrated_probability": None,
                    "error_code": NativeInferenceContract.ERR_INFERENCE_FAILED,
                    "error_message": "An internal error occurred during model scoring",
                    "latency_ms": round(latency_ms, 3),
                },
            )


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """Starts the HTTP inference microservice on host:port."""
    server_address = (host, port)
    httpd = http.server.HTTPServer(server_address, SentinelInferenceHandler)
    logger.info(f"SENTINEL AI Native ML Inference Service running on http://{host}:{port}")
    logger.info(f"Active Model: {REGISTRY.active_model_id} (Version: {REGISTRY.active_model_version})")
    logger.info("Endpoints: GET /health | POST /v1/predict | GET /v1/models")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutdown signal received. Stopping server...")
    finally:
        httpd.server_close()
        logger.info("Server terminated cleanly.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="SENTINEL AI Native ML Inference Service")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Host interface to bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port to bind (default: 8000)")
    args = parser.parse_args()

    run_server(host=args.host, port=args.port)
