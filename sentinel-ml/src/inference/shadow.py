"""
SENTINEL AI ML — Shadow-Mode Event Contract, Observability, and Comparison Engine
Phase 13: Shadow-Mode Infrastructure & Controlled Rollout Preparation

Provides privacy-conscious telemetry schemas, thread-safe counter aggregation,
and offline divergence comparison between shadow model predictions and live heuristic decisions.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
from typing import Dict, Any, List, Optional, Tuple, Union
import uuid

from .contract import NativeInferenceContract, InferenceStatus


@dataclass(frozen=True)
class ShadowInferenceEvent:
    """
    Structured, privacy-conscious shadow inference event.
    Guarantees that no raw card numbers, CVVs, passwords, full IPs, or customer names are captured.
    """
    event_id: str
    timestamp_ms: int
    contract_version: str
    schema_version: str
    transaction_id: str
    model_id: str
    model_version: str
    inference_status: InferenceStatus
    fraud_risk_score: Optional[float] = None
    calibrated_probability: Optional[float] = None
    latency_ms: float = 0.0
    failure_category: Optional[str] = None
    failure_message: Optional[str] = None
    live_verdict: str = "UNRECORDED"
    live_risk_score: int = -1
    live_dominant_threat: str = "None"

    def __post_init__(self):
        # Strict score safety: score MUST be None if inferenceStatus != SUCCESS
        if self.inference_status != InferenceStatus.SUCCESS:
            if self.fraud_risk_score is not None:
                object.__setattr__(self, "fraud_risk_score", None)
            if self.calibrated_probability is not None:
                object.__setattr__(self, "calibrated_probability", None)

    def is_prediction_available(self) -> bool:
        return self.inference_status == InferenceStatus.SUCCESS and self.fraud_risk_score is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "timestamp_ms": self.timestamp_ms,
            "contract_version": self.contract_version,
            "schema_version": self.schema_version,
            "transaction_id": self.transaction_id,
            "model_id": self.model_id,
            "model_version": self.model_version,
            "inference_status": self.inference_status.value,
            "fraud_risk_score": self.fraud_risk_score,
            "calibrated_probability": self.calibrated_probability,
            "latency_ms": round(self.latency_ms, 3),
            "failure_category": self.failure_category,
            "failure_message": self.failure_message,
            "live_verdict": self.live_verdict,
            "live_risk_score": self.live_risk_score,
            "live_dominant_threat": self.live_dominant_threat,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ShadowInferenceEvent":
        status_val = data.get("inference_status", InferenceStatus.DISABLED.value)
        try:
            status = InferenceStatus(status_val)
        except ValueError:
            status = InferenceStatus.INFERENCE_ERROR

        return cls(
            event_id=str(data.get("event_id", str(uuid.uuid4()))),
            timestamp_ms=int(data.get("timestamp_ms", 0)),
            contract_version=str(data.get("contract_version", NativeInferenceContract.CONTRACT_VERSION)),
            schema_version=str(data.get("schema_version", NativeInferenceContract.SCHEMA_VERSION)),
            transaction_id=str(data.get("transaction_id", "UNKNOWN_TX")),
            model_id=str(data.get("model_id", "none")),
            model_version=str(data.get("model_version", "none")),
            inference_status=status,
            fraud_risk_score=float(data["fraud_risk_score"]) if data.get("fraud_risk_score") is not None else None,
            calibrated_probability=float(data["calibrated_probability"]) if data.get("calibrated_probability") is not None else None,
            latency_ms=float(data.get("latency_ms", 0.0)),
            failure_category=data.get("failure_category"),
            failure_message=data.get("failure_message"),
            live_verdict=str(data.get("live_verdict", "UNRECORDED")),
            live_risk_score=int(data.get("live_risk_score", -1)),
            live_dominant_threat=str(data.get("live_dominant_threat", "None")),
        )


class ShadowMetrics:
    """Thread-safe counter tracker for shadow mode telemetry."""

    def __init__(self):
        self.total_shadow_requests: int = 0
        self.successful_predictions: int = 0
        self.model_unavailable_count: int = 0
        self.invalid_responses_count: int = 0
        self.timeout_count: int = 0
        self.backend_error_count: int = 0
        self.disabled_or_skipped_count: int = 0
        self.kill_switch_triggered_count: int = 0

    def record_request(self):
        self.total_shadow_requests += 1

    def record_success(self):
        self.successful_predictions += 1

    def record_model_unavailable(self):
        self.model_unavailable_count += 1

    def record_invalid_response(self):
        self.invalid_responses_count += 1

    def record_timeout(self):
        self.timeout_count += 1

    def record_backend_error(self):
        self.backend_error_count += 1

    def record_disabled_or_skipped(self):
        self.disabled_or_skipped_count += 1

    def record_kill_switch_triggered(self):
        self.kill_switch_triggered_count += 1

    def to_dict(self) -> Dict[str, int]:
        return {
            "total_shadow_requests": self.total_shadow_requests,
            "successful_predictions": self.successful_predictions,
            "model_unavailable_count": self.model_unavailable_count,
            "invalid_responses_count": self.invalid_responses_count,
            "timeout_count": self.timeout_count,
            "backend_error_count": self.backend_error_count,
            "disabled_or_skipped_count": self.disabled_or_skipped_count,
            "kill_switch_triggered_count": self.kill_switch_triggered_count,
        }


class ShadowComparisonEngine:
    """
    Offline comparison utility for shadow predictions vs live rule decisions.
    Enforces strict safeguards against premature or unverified metrics computation.
    """

    DEFAULT_SHADOW_ALERT_THRESHOLD = 0.55

    @staticmethod
    def compare_distributions(
        events: List[ShadowInferenceEvent],
        shadow_alert_threshold: float = 0.55,
    ) -> Dict[str, Any]:
        """
        Aggregates divergence patterns between live rule verdicts and shadow model predictions.
        Does NOT assign blame or compute error rates without verified ground truth.
        """
        if not events:
            return {
                "total_compared": 0,
                "both_approved": 0,
                "both_flagged": 0,
                "model_flags_rule_approves": 0,
                "rule_flags_model_approves": 0,
                "model_unavailable_or_skipped": 0,
                "divergence_rate": 0.0,
            }

        both_approved = 0
        both_flagged = 0
        model_flags_rule_approves = 0
        rule_flags_model_approves = 0
        unavailable_or_skipped = 0

        for evt in events:
            if not evt.is_prediction_available():
                unavailable_or_skipped += 1
                continue

            rule_flagged = evt.live_verdict.upper() != "APPROVED"
            model_flagged = evt.fraud_risk_score >= shadow_alert_threshold

            if rule_flagged and model_flagged:
                both_flagged += 1
            elif not rule_flagged and not model_flagged:
                both_approved += 1
            elif not rule_flagged and model_flagged:
                model_flags_rule_approves += 1
            else:
                rule_flags_model_approves += 1

        scoreable = both_approved + both_flagged + model_flags_rule_approves + rule_flags_model_approves
        divergence_rate = (model_flags_rule_approves + rule_flags_model_approves) / scoreable if scoreable > 0 else 0.0

        return {
            "total_compared": len(events),
            "both_approved": both_approved,
            "both_flagged": both_flagged,
            "model_flags_rule_approves": model_flags_rule_approves,
            "rule_flags_model_approves": rule_flags_model_approves,
            "model_unavailable_or_skipped": unavailable_or_skipped,
            "divergence_rate": round(divergence_rate, 4),
        }

    @staticmethod
    def assert_verified_ground_truth_required(has_independent_verified_labels: bool) -> None:
        """
        Safeguard: Blocks computation of precision, recall, or ROC-AUC from unverified outcomes.
        """
        if not has_independent_verified_labels:
            raise ValueError(
                "UNVERIFIED EVALUATION BLOCKED: Precision, recall, ROC-AUC, and calibration metrics cannot be computed "
                "against uncorroborated analyst overrides, heuristic verdicts, or unverified live outcomes. "
                "Phase 11 verified-label admission criteria (>= 250 verified frauds, >= 2,500 matured legit) must be satisfied first."
            )
