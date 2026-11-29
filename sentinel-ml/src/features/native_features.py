"""
SENTINEL AI ML — Sentinel-Native Feature Extraction and Schema Validation Engine
Implements deterministic, leak-free feature calculations matching the audited
Java application rules and configs/native_feature_schema.yaml.
"""

from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple, Union
import numpy as np
import pandas as pd


NATIVE_FEATURE_NAMES = [
    "amount",
    "amount_zscore",
    "tx_velocity_60s",
    "is_vpn_tor",
    "device_trust_match",
    "impossible_travel_flag",
    "card_network_code",
    "utc_hour_of_day",
    "utc_day_of_week",
]

CARD_NETWORK_MAP = {
    "visa": 1,
    "mastercard": 2,
    "amex": 3,
    "american express": 3,
    "discover": 4,
}


def compute_amount_zscore(
    amount: float,
    historical_avg: Optional[float] = None,
    std_dev: Optional[float] = None,
    tx_count: Optional[int] = None,
) -> float:
    """
    Computes spending Z-score using cardholder's baseline.
    Cold-start behavior: returns 0.0 if tx_count is None or <= 0, or parameters missing.
    Matches AmountSpikeDetector.java: z = (amount - mean) / max(10.0, stdDev).
    """
    if tx_count is None or tx_count <= 0 or historical_avg is None:
        return 0.0

    effective_std = max(10.0, std_dev if std_dev is not None else 10.0)
    z_score = (amount - historical_avg) / effective_std
    # Clamp to valid contract range [-5.0, 50.0]
    return float(np.clip(z_score, -5.0, 50.0))


def compute_velocity_60s(
    current_ts_ms: int,
    user_timestamps_ms: Optional[List[int]] = None,
) -> int:
    """
    Calculates transaction count in rolling window [current_ts - 60000ms, current_ts].
    STRICT TEMPORAL CAUSALITY: Timestamps > current_ts are strictly excluded.
    If user_timestamps_ms is empty or None, defaults to 1 (current transaction).
    """
    if not user_timestamps_ms:
        return 1

    window_start = current_ts_ms - 60000
    # Include strictly past/current events within the 60s lookback window
    count = sum(1 for t in user_timestamps_ms if window_start <= t <= current_ts_ms)
    # Ensure current transaction is counted (minimum 1)
    return max(1, count)


def compute_device_trust_match(
    device_hash: Optional[str],
    trusted_device_hash: Optional[str],
) -> int:
    """
    Determines device recognition code:
    1: Trusted device match
    0: Unrecognized device
    -1: Unassigned / unseasoned profile
    Matches DeviceFingerprintDetector.java.
    """
    if not device_hash or device_hash == "DEV_UNASSIGNED" or not trusted_device_hash:
        return -1
    if device_hash.strip().lower() == trusted_device_hash.strip().lower():
        return 1
    return 0


def compute_impossible_travel_flag(
    current_location: Optional[str],
    current_ts_ms: int,
    last_seen_location: Optional[str],
    last_seen_ts_ms: Optional[int],
) -> int:
    """
    Flags physical travel speed violations (< 30 minutes between differing locations).
    STRICT CAUSALITY: Requires last_seen_ts_ms < current_ts_ms.
    Matches GeoLocationAnomalyDetector.java.
    """
    if not current_location or not last_seen_location or last_seen_ts_ms is None:
        return 0

    if current_location.strip().lower() == last_seen_location.strip().lower():
        return 0

    elapsed_ms = current_ts_ms - last_seen_ts_ms
    if elapsed_ms <= 0:
        # Out of order or concurrent identical timestamp
        return 0

    elapsed_minutes = elapsed_ms / (1000 * 60)
    if elapsed_minutes < 30.0:
        return 1
    return 0


def compute_card_network_code(card_masked: Optional[str]) -> int:
    """
    Extracts card brand prefix into discrete numeric code:
    0: Other / Unknown
    1: Visa
    2: Mastercard
    3: American Express
    4: Discover
    """
    if not card_masked:
        return 0

    normalized = card_masked.strip().lower()
    for prefix, code in CARD_NETWORK_MAP.items():
        if normalized.startswith(prefix):
            return code
    return 0


def compute_utc_hour_of_day(timestamp_ms: int) -> int:
    """
    Extracts UTC hour (0-23) deterministically from Unix epoch timestamp.
    """
    dt = datetime.fromtimestamp(timestamp_ms / 1000.0, tz=timezone.utc)
    return int(dt.hour)


def compute_utc_day_of_week(timestamp_ms: int) -> int:
    """
    Extracts ISO-8601 day-of-week (1 = Monday, ..., 7 = Sunday) in UTC.
    """
    dt = datetime.fromtimestamp(timestamp_ms / 1000.0, tz=timezone.utc)
    return int(dt.isoweekday())


class NativeFeatureExtractor:
    """
    Deterministic feature extractor and validator for Sentinel-Native 9-feature vectors.
    """

    @staticmethod
    def extract_vector(
        tx: Dict[str, Any],
        profile: Optional[Dict[str, Any]] = None,
        session_timestamps_ms: Optional[List[int]] = None,
    ) -> np.ndarray:
        """
        Extracts an ordered float32 tensor of shape (9,) matching NATIVE_FEATURE_NAMES.
        Validates core invariants (e.g. positive amount, non-null timestamp).
        """
        amount = float(tx.get("amount", 0.0))
        if amount <= 0.0:
            raise ValueError(f"Transaction amount must be strictly positive, got: {amount}")

        timestamp_ms = int(tx.get("timestamp", 0))
        if timestamp_ms <= 0:
            raise ValueError(f"Transaction timestamp must be positive epoch millis, got: {timestamp_ms}")

        # Profile parameters
        prof = profile or {}
        hist_avg = prof.get("historicalAverageAmount")
        std_dev = prof.get("standardDeviation")
        tx_count = prof.get("transactionCount", 0)

        # 1. amount
        f0 = float(amount)
        # 2. amount_zscore
        f1 = float(compute_amount_zscore(amount, hist_avg, std_dev, tx_count))
        # 3. tx_velocity_60s
        f2 = float(compute_velocity_60s(timestamp_ms, session_timestamps_ms))
        # 4. is_vpn_tor
        vpn_val = tx.get("vpnOrTor", tx.get("is_vpn_tor", False))
        f3 = 1.0 if bool(vpn_val) else 0.0
        # 5. device_trust_match
        dev_hash = tx.get("deviceHash", tx.get("device_hash"))
        trusted_hash = prof.get("trustedDeviceHash", prof.get("trusted_device"))
        f4 = float(compute_device_trust_match(dev_hash, trusted_hash))
        # 6. impossible_travel_flag
        curr_loc = tx.get("location")
        last_loc = prof.get("lastSeenLocation", prof.get("last_seen_location"))
        last_ts = prof.get("lastSeenTimestamp", prof.get("last_seen_timestamp"))
        f5 = float(compute_impossible_travel_flag(curr_loc, timestamp_ms, last_loc, last_ts))
        # 7. card_network_code
        card_str = tx.get("cardMasked", tx.get("card_masked"))
        f6 = float(compute_card_network_code(card_str))
        # 8. utc_hour_of_day
        f7 = float(compute_utc_hour_of_day(timestamp_ms))
        # 9. utc_day_of_week
        f8 = float(compute_utc_day_of_week(timestamp_ms))

        vector = np.array([f0, f1, f2, f3, f4, f5, f6, f7, f8], dtype=np.float32)
        return vector

    @staticmethod
    def validate_vector(vector: np.ndarray) -> Tuple[bool, List[str]]:
        """
        Validates a 9-feature float32 vector against the schema invariants.
        Returns (is_valid, list_of_violations).
        """
        violations = []
        if vector.shape != (9,):
            return False, [f"Invalid shape: expected (9,), got {vector.shape}"]

        if np.isnan(vector).any():
            violations.append(f"Vector contains NaN at indices: {np.where(np.isnan(vector))[0].tolist()}")

        # amount > 0
        if vector[0] <= 0.0:
            violations.append(f"amount must be > 0.0, got {vector[0]}")

        # amount_zscore in [-5.0, 50.0]
        if not (-5.0 <= vector[1] <= 50.0):
            violations.append(f"amount_zscore out of bounds [-5.0, 50.0]: got {vector[1]}")

        # tx_velocity_60s >= 1.0
        if vector[2] < 1.0:
            violations.append(f"tx_velocity_60s must be >= 1.0, got {vector[2]}")

        # is_vpn_tor in {0.0, 1.0}
        if vector[3] not in (0.0, 1.0):
            violations.append(f"is_vpn_tor must be 0.0 or 1.0, got {vector[3]}")

        # device_trust_match in {-1.0, 0.0, 1.0}
        if vector[4] not in (-1.0, 0.0, 1.0):
            violations.append(f"device_trust_match must be -1.0, 0.0, or 1.0, got {vector[4]}")

        # impossible_travel_flag in {0.0, 1.0}
        if vector[5] not in (0.0, 1.0):
            violations.append(f"impossible_travel_flag must be 0.0 or 1.0, got {vector[5]}")

        # card_network_code in {0.0, 1.0, 2.0, 3.0, 4.0}
        if vector[6] not in (0.0, 1.0, 2.0, 3.0, 4.0):
            violations.append(f"card_network_code must be in [0, 4], got {vector[6]}")

        # utc_hour_of_day in [0, 23]
        if not (0.0 <= vector[7] <= 23.0):
            violations.append(f"utc_hour_of_day must be in [0, 23], got {vector[7]}")

        # utc_day_of_week in [1, 7]
        if not (1.0 <= vector[8] <= 7.0):
            violations.append(f"utc_day_of_week must be in [1, 7], got {vector[8]}")

        return (len(violations) == 0, violations)
