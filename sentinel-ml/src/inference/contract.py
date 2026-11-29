"""
SENTINEL AI ML — Sentinel-Native ML Inference Contract Specification and Validation Engine
Version: 1.0.0
Schema: sentinel_native_features (v2.0.0)

Implements bidirectional validation, feature bounds checking, non-finite value rejection,
and response safety for the Java-Python inference interface.
"""

from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Dict, Any, List, Optional, Tuple, Union
import uuid

from ..features.native_features import NATIVE_FEATURE_NAMES


class InferenceStatus(str, Enum):
    """Execution status for native ML inference."""
    SUCCESS = "SUCCESS"
    DISABLED = "DISABLED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    INVALID_INPUT = "INVALID_INPUT"
    INCOMPATIBLE_VERSION = "INCOMPATIBLE_VERSION"
    TIMEOUT = "TIMEOUT"
    INFERENCE_ERROR = "INFERENCE_ERROR"


class NativeInferenceContract:
    """Constants and validation definitions for Native ML Inference."""

    CONTRACT_VERSION: str = "1.0.0"
    SCHEMA_VERSION: str = "2.0.0"
    SCHEMA_NAME: str = "sentinel_native_features"
    FEATURE_COUNT: int = 9

    FEATURE_NAMES: List[str] = list(NATIVE_FEATURE_NAMES)

    # Valid ranges and discrete allowed values
    AMOUNT_MIN: float = 0.01
    AMOUNT_MAX: float = 1000000.0
    AMOUNT_ZSCORE_MIN: float = -5.0
    AMOUNT_ZSCORE_MAX: float = 50.0
    VELOCITY_60S_MIN: float = 1.0
    VELOCITY_60S_MAX: float = 1000.0
    HOUR_MIN: float = 0.0
    HOUR_MAX: float = 23.0
    DAY_MIN: float = 1.0
    DAY_MAX: float = 7.0

    ALLOWED_VPN_TOR: Tuple[float, ...] = (0.0, 1.0)
    ALLOWED_DEVICE_TRUST: Tuple[float, ...] = (-1.0, 0.0, 1.0)
    ALLOWED_IMPOSSIBLE_TRAVEL: Tuple[float, ...] = (0.0, 1.0)
    ALLOWED_CARD_NETWORK_CODES: Tuple[float, ...] = (0.0, 1.0, 2.0, 3.0, 4.0)

    # Standard error codes matching Java contract
    ERR_ADAPTER_DISABLED = "ERR_ADAPTER_DISABLED"
    ERR_CONTRACT_VERSION_MISMATCH = "ERR_CONTRACT_VERSION_MISMATCH"
    ERR_SCHEMA_VERSION_MISMATCH = "ERR_SCHEMA_VERSION_MISMATCH"
    ERR_INVALID_FEATURE_COUNT = "ERR_INVALID_FEATURE_COUNT"
    ERR_NON_FINITE_INPUT = "ERR_NON_FINITE_INPUT"
    ERR_INVALID_FEATURE_BOUNDS = "ERR_INVALID_FEATURE_BOUNDS"
    ERR_MODEL_UNAVAILABLE = "ERR_MODEL_UNAVAILABLE"
    ERR_TIMEOUT = "ERR_TIMEOUT"
    ERR_INFERENCE_FAILED = "ERR_INFERENCE_FAILED"
    ERR_INVALID_MODEL_OUTPUT = "ERR_INVALID_MODEL_OUTPUT"


@dataclass(frozen=True)
class NativeInferenceRequest:
    """Immutable request payload for native ML inference."""
    contract_version: str
    request_id: str
    transaction_id: str
    feature_timestamp_ms: int
    schema_version: str
    features: List[float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "request_id": self.request_id,
            "transaction_id": self.transaction_id,
            "feature_timestamp_ms": self.feature_timestamp_ms,
            "schema_version": self.schema_version,
            "features": list(self.features),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NativeInferenceRequest":
        return cls(
            contract_version=str(data.get("contract_version", "")),
            request_id=str(data.get("request_id", "")),
            transaction_id=str(data.get("transaction_id", "")),
            feature_timestamp_ms=int(data.get("feature_timestamp_ms", 0)),
            schema_version=str(data.get("schema_version", "")),
            features=[float(x) for x in data.get("features", [])],
        )


@dataclass(frozen=True)
class NativeInferenceResponse:
    """Immutable response payload from native ML inference."""
    contract_version: str
    request_id: str
    model_id: str
    model_version: str
    status: InferenceStatus
    fraud_risk_score: Optional[float] = None
    calibrated_probability: Optional[float] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    latency_ms: float = 0.0

    def __post_init__(self):
        # Enforce safety invariant: score MUST be None if status is not SUCCESS
        if self.status != InferenceStatus.SUCCESS:
            if self.fraud_risk_score is not None:
                object.__setattr__(self, "fraud_risk_score", None)
            if self.calibrated_probability is not None:
                object.__setattr__(self, "calibrated_probability", None)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "request_id": self.request_id,
            "model_id": self.model_id,
            "model_version": self.model_version,
            "status": self.status.value,
            "fraud_risk_score": self.fraud_risk_score,
            "calibrated_probability": self.calibrated_probability,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "latency_ms": round(self.latency_ms, 3),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NativeInferenceResponse":
        status_val = data.get("status", InferenceStatus.INFERENCE_ERROR.value)
        try:
            status = InferenceStatus(status_val)
        except ValueError:
            status = InferenceStatus.INFERENCE_ERROR

        return cls(
            contract_version=str(data.get("contract_version", "")),
            request_id=str(data.get("request_id", "")),
            model_id=str(data.get("model_id", "")),
            model_version=str(data.get("model_version", "")),
            status=status,
            fraud_risk_score=float(data["fraud_risk_score"]) if data.get("fraud_risk_score") is not None else None,
            calibrated_probability=float(data["calibrated_probability"]) if data.get("calibrated_probability") is not None else None,
            error_code=data.get("error_code"),
            error_message=data.get("error_message"),
            latency_ms=float(data.get("latency_ms", 0.0)),
        )


def validate_request_payload(payload: Dict[str, Any]) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Validates a raw inference request payload against contract invariants.
    Returns: (is_valid, error_code, error_message)
    """
    if not isinstance(payload, dict):
        return False, NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS, "Payload must be a dictionary"

    cv = payload.get("contract_version")
    if cv != NativeInferenceContract.CONTRACT_VERSION:
        return (
            False,
            NativeInferenceContract.ERR_CONTRACT_VERSION_MISMATCH,
            f"Unsupported contract version: {cv} (expected {NativeInferenceContract.CONTRACT_VERSION})",
        )

    sv = payload.get("schema_version")
    if sv != NativeInferenceContract.SCHEMA_VERSION:
        return (
            False,
            NativeInferenceContract.ERR_SCHEMA_VERSION_MISMATCH,
            f"Unsupported schema version: {sv} (expected {NativeInferenceContract.SCHEMA_VERSION})",
        )

    req_id = payload.get("request_id")
    if not req_id or not str(req_id).strip():
        return False, NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS, "request_id cannot be null or empty"

    tx_id = payload.get("transaction_id")
    if not tx_id or not str(tx_id).strip():
        return False, NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS, "transaction_id cannot be null or empty"

    ts = payload.get("feature_timestamp_ms")
    if ts is None or not isinstance(ts, (int, float)) or ts <= 0:
        return False, NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS, f"feature_timestamp_ms must be positive epoch ms: {ts}"

    features = payload.get("features")
    if not isinstance(features, (list, tuple)):
        return False, NativeInferenceContract.ERR_INVALID_FEATURE_COUNT, "features must be a list"

    if len(features) != NativeInferenceContract.FEATURE_COUNT:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_COUNT,
            f"Invalid feature count: {len(features)} (expected {NativeInferenceContract.FEATURE_COUNT})",
        )

    # Check for non-finite values (NaN, +Inf, -Inf)
    for idx, val in enumerate(features):
        if val is None or not isinstance(val, (int, float)) or math.isnan(val) or math.isinf(val):
            feat_name = NativeInferenceContract.FEATURE_NAMES[idx]
            return (
                False,
                NativeInferenceContract.ERR_NON_FINITE_INPUT,
                f"Feature[{idx}] ({feat_name}) is non-finite or null: {val}",
            )

    # Validate feature ranges
    # 0: amount
    amt = float(features[0])
    if amt < NativeInferenceContract.AMOUNT_MIN or amt > NativeInferenceContract.AMOUNT_MAX:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"amount out of bounds: {amt} (expected [{NativeInferenceContract.AMOUNT_MIN}, {NativeInferenceContract.AMOUNT_MAX}])",
        )

    # 1: amount_zscore
    zscore = float(features[1])
    if zscore < NativeInferenceContract.AMOUNT_ZSCORE_MIN or zscore > NativeInferenceContract.AMOUNT_ZSCORE_MAX:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"amount_zscore out of bounds: {zscore} (expected [{NativeInferenceContract.AMOUNT_ZSCORE_MIN}, {NativeInferenceContract.AMOUNT_ZSCORE_MAX}])",
        )

    # 2: tx_velocity_60s
    vel = float(features[2])
    if vel < NativeInferenceContract.VELOCITY_60S_MIN or vel > NativeInferenceContract.VELOCITY_60S_MAX:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"tx_velocity_60s out of bounds: {vel} (expected [{NativeInferenceContract.VELOCITY_60S_MIN}, {NativeInferenceContract.VELOCITY_60S_MAX}])",
        )

    # 3: is_vpn_tor
    if float(features[3]) not in NativeInferenceContract.ALLOWED_VPN_TOR:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"is_vpn_tor invalid discrete value: {features[3]} (expected {NativeInferenceContract.ALLOWED_VPN_TOR})",
        )

    # 4: device_trust_match
    if float(features[4]) not in NativeInferenceContract.ALLOWED_DEVICE_TRUST:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"device_trust_match invalid discrete value: {features[4]} (expected {NativeInferenceContract.ALLOWED_DEVICE_TRUST})",
        )

    # 5: impossible_travel_flag
    if float(features[5]) not in NativeInferenceContract.ALLOWED_IMPOSSIBLE_TRAVEL:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"impossible_travel_flag invalid discrete value: {features[5]} (expected {NativeInferenceContract.ALLOWED_IMPOSSIBLE_TRAVEL})",
        )

    # 6: card_network_code
    if float(features[6]) not in NativeInferenceContract.ALLOWED_CARD_NETWORK_CODES:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"card_network_code invalid discrete value: {features[6]} (expected {NativeInferenceContract.ALLOWED_CARD_NETWORK_CODES})",
        )

    # 7: utc_hour_of_day
    hour = float(features[7])
    if hour < NativeInferenceContract.HOUR_MIN or hour > NativeInferenceContract.HOUR_MAX:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"utc_hour_of_day out of bounds: {hour} (expected [{NativeInferenceContract.HOUR_MIN}, {NativeInferenceContract.HOUR_MAX}])",
        )

    # 8: utc_day_of_week
    day = float(features[8])
    if day < NativeInferenceContract.DAY_MIN or day > NativeInferenceContract.DAY_MAX:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_FEATURE_BOUNDS,
            f"utc_day_of_week out of bounds: {day} (expected [{NativeInferenceContract.DAY_MIN}, {NativeInferenceContract.DAY_MAX}])",
        )

    return True, None, None


def validate_response_payload(
    payload: Dict[str, Any],
    expected_request_id: Optional[str] = None,
) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Validates a raw inference response payload against contract invariants.
    Guarantees correlation ID consistency and verifies that no score is fabricated on failure.
    Returns: (is_valid, error_code, error_message)
    """
    if not isinstance(payload, dict):
        return False, NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT, "Response payload must be a dictionary"

    cv = payload.get("contract_version")
    if cv != NativeInferenceContract.CONTRACT_VERSION:
        return (
            False,
            NativeInferenceContract.ERR_CONTRACT_VERSION_MISMATCH,
            f"Response contract version mismatch: {cv}",
        )

    req_id = payload.get("request_id")
    if expected_request_id and req_id != expected_request_id:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
            f"Correlation ID mismatch: expected {expected_request_id}, got {req_id}",
        )

    status_str = payload.get("status")
    try:
        status = InferenceStatus(status_str)
    except ValueError:
        return (
            False,
            NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
            f"Invalid response status: {status_str}",
        )

    score = payload.get("fraud_risk_score")

    if status != InferenceStatus.SUCCESS:
        # Score must be None/null on failure
        if score is not None:
            return (
                False,
                NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                f"Score safety violation: status is {status.value} but fraud_risk_score is present ({score})",
            )
    else:
        # Score must be finite and within [0.0, 1.0]
        if score is None or not isinstance(score, (int, float)) or math.isnan(score) or math.isinf(score):
            return (
                False,
                NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                f"Invalid fraud_risk_score for SUCCESS response: {score}",
            )
        if score < 0.0 or score > 1.0:
            return (
                False,
                NativeInferenceContract.ERR_INVALID_MODEL_OUTPUT,
                f"fraud_risk_score out of probability bounds [0.0, 1.0]: {score}",
            )

    return True, None, None
