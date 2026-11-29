"""
SENTINEL AI ML — Phase 6: Controlled Native Anomaly-Detection Experiment
Compares Robust Statistical Distance against Isolation Forest on Sentinel-Native features.

Enforces strict boundaries:
- Point-in-time feature extraction with zero lookahead leakage
- Chronological train/validation/test partitioning (70/15/15)
- Learned transformations and anomaly models fit strictly on training fold
- Thresholds calibrated on validation fold under target contamination quantiles
- Held-out test fold evaluated exactly once
- Honest reporting: Anomaly scores are NOT fraud probabilities, and classification metrics
  (PR-AUC, ROC-AUC) are explicitly marked uncomputable due to lack of verified fraud labels.
"""

import os
import sys
import json
import time
import sqlite3
import joblib
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional

# Ensure project root is in sys.path for direct script execution
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd
import yaml
from sklearn.ensemble import IsolationForest

from src.features.native_features import (
    NATIVE_FEATURE_NAMES,
    NativeFeatureExtractor,
)
from src.evaluation.unified_evaluation import (
    evaluate_unsupervised_anomaly,
    benchmark_inference_latency,
    _compute_distribution,
)


class RobustStatisticalAnomalyDetector:
    """
    Model 1: Robust Statistical Distance Baseline.
    Measures multi-attribute deviation from historical normal distributions using
    Median Absolute Deviation (MAD) for continuous features and additive penalties
    for discrete risk flags.
    """

    def __init__(
        self,
        continuous_indices: Optional[List[int]] = None,
        discrete_indices: Optional[List[int]] = None,
        mad_multiplier: float = 1.4826,
        eps: float = 1e-4,
        discrete_weights: Optional[Dict[str, float]] = None,
    ):
        self.continuous_indices = continuous_indices or [0, 1, 2, 7, 8]
        self.discrete_indices = discrete_indices or [3, 4, 5, 6]
        self.mad_multiplier = mad_multiplier
        self.eps = eps
        self.discrete_weights = discrete_weights or {
            "is_vpn_tor": 3.0,
            "device_unrecognized": 1.5,
            "device_unassigned": 0.5,
            "impossible_travel": 5.0,
            "card_unknown": 0.5,
        }

        self.medians: Optional[np.ndarray] = None
        self.scales: Optional[np.ndarray] = None
        self.operating_threshold: Optional[float] = None
        self.feature_names = NATIVE_FEATURE_NAMES

    def fit(self, X: np.ndarray) -> "RobustStatisticalAnomalyDetector":
        """Computes robust location (median) and scale (MAD) strictly on training data."""
        X_arr = np.asarray(X, dtype=np.float32)
        n_features = X_arr.shape[1]

        self.medians = np.zeros(n_features, dtype=np.float32)
        self.scales = np.ones(n_features, dtype=np.float32)

        for j in self.continuous_indices:
            col = X_arr[:, j]
            med = float(np.median(col))
            mad = float(np.median(np.abs(col - med)))
            scale = max(self.eps, self.mad_multiplier * mad)
            self.medians[j] = med
            self.scales[j] = scale

        return self

    def score_samples(self, X: np.ndarray) -> np.ndarray:
        """Computes robust statistical distance for each transaction."""
        if self.medians is None or self.scales is None:
            raise ValueError("Model must be fitted before scoring samples.")

        X_arr = np.asarray(X, dtype=np.float32)
        scores = np.zeros(len(X_arr), dtype=np.float32)

        # 1. Continuous deviation: sum of normalized robust absolute differences
        for j in self.continuous_indices:
            deviation = np.abs(X_arr[:, j] - self.medians[j]) / self.scales[j]
            scores += deviation

        # 2. Discrete risk flags
        # Feature 3: is_vpn_tor
        vpn_w = self.discrete_weights.get("is_vpn_tor", 3.0)
        scores += (X_arr[:, 3] == 1.0).astype(np.float32) * vpn_w

        # Feature 4: device_trust_match (1=trusted, 0=unrecognized, -1=unassigned)
        dev_unrec_w = self.discrete_weights.get("device_unrecognized", 1.5)
        dev_unass_w = self.discrete_weights.get("device_unassigned", 0.5)
        scores += (X_arr[:, 4] == 0.0).astype(np.float32) * dev_unrec_w
        scores += (X_arr[:, 4] == -1.0).astype(np.float32) * dev_unass_w

        # Feature 5: impossible_travel_flag
        travel_w = self.discrete_weights.get("impossible_travel", 5.0)
        scores += (X_arr[:, 5] == 1.0).astype(np.float32) * travel_w

        # Feature 6: card_network_code (0=unknown/other)
        card_unk_w = self.discrete_weights.get("card_unknown", 0.5)
        scores += (X_arr[:, 6] == 0.0).astype(np.float32) * card_unk_w

        return scores

    def explain_deviation(self, x: np.ndarray) -> Dict[str, float]:
        """Calculates per-feature deviation breakdown for a single transaction vector."""
        if self.medians is None or self.scales is None:
            raise ValueError("Model must be fitted before explaining deviations.")

        x_arr = np.asarray(x, dtype=np.float32).ravel()
        deviations = {}

        for j in self.continuous_indices:
            feat_name = self.feature_names[j]
            dev = float(np.abs(x_arr[j] - self.medians[j]) / self.scales[j])
            deviations[feat_name] = round(dev, 4)

        # Discrete
        vpn_w = self.discrete_weights.get("is_vpn_tor", 3.0)
        deviations["is_vpn_tor"] = round(vpn_w if x_arr[3] == 1.0 else 0.0, 4)

        dev_unrec_w = self.discrete_weights.get("device_unrecognized", 1.5)
        dev_unass_w = self.discrete_weights.get("device_unassigned", 0.5)
        if x_arr[4] == 0.0:
            deviations["device_trust_match"] = round(dev_unrec_w, 4)
        elif x_arr[4] == -1.0:
            deviations["device_trust_match"] = round(dev_unass_w, 4)
        else:
            deviations["device_trust_match"] = 0.0

        travel_w = self.discrete_weights.get("impossible_travel", 5.0)
        deviations["impossible_travel_flag"] = round(travel_w if x_arr[5] == 1.0 else 0.0, 4)

        card_unk_w = self.discrete_weights.get("card_unknown", 0.5)
        deviations["card_network_code"] = round(card_unk_w if x_arr[6] == 0.0 else 0.0, 4)

        return deviations

    def save(self, filepath: str) -> None:
        """Serializes fitted detector parameters to JSON."""
        state = {
            "continuous_indices": self.continuous_indices,
            "discrete_indices": self.discrete_indices,
            "mad_multiplier": self.mad_multiplier,
            "eps": self.eps,
            "discrete_weights": self.discrete_weights,
            "medians": self.medians.tolist() if self.medians is not None else None,
            "scales": self.scales.tolist() if self.scales is not None else None,
            "operating_threshold": self.operating_threshold,
            "feature_names": self.feature_names,
        }
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)

    @classmethod
    def load(cls, filepath: str) -> "RobustStatisticalAnomalyDetector":
        """Deserializes detector from JSON."""
        with open(filepath, "r", encoding="utf-8") as f:
            state = json.load(f)

        detector = cls(
            continuous_indices=state["continuous_indices"],
            discrete_indices=state["discrete_indices"],
            mad_multiplier=state["mad_multiplier"],
            eps=state["eps"],
            discrete_weights=state["discrete_weights"],
        )
        detector.medians = np.array(state["medians"], dtype=np.float32) if state["medians"] else None
        detector.scales = np.array(state["scales"], dtype=np.float32) if state["scales"] else None
        detector.operating_threshold = state.get("operating_threshold")
        detector.feature_names = state.get("feature_names", NATIVE_FEATURE_NAMES)
        return detector


class IsolationForestAnomalyDetector:
    """
    Model 2: Isolation Forest Baseline.
    Recursively partitions the 9-dimensional Sentinel-Native feature space.
    Inverts scikit-learn's score_samples so higher scores denote greater anomaly.
    """

    def __init__(
        self,
        n_estimators: int = 200,
        max_samples: int = 256,
        contamination: float = 0.01,
        random_state: int = 42,
        n_jobs: int = -1,
    ):
        self.n_estimators = n_estimators
        self.max_samples = max_samples
        self.contamination = contamination
        self.random_state = random_state
        self.n_jobs = n_jobs

        self.model = IsolationForest(
            n_estimators=self.n_estimators,
            max_samples=self.max_samples,
            contamination=self.contamination,
            random_state=self.random_state,
            n_jobs=self.n_jobs,
        )
        self.operating_threshold: Optional[float] = None
        self.feature_names = NATIVE_FEATURE_NAMES
        self.training_medians: Optional[np.ndarray] = None
        self.training_iqrs: Optional[np.ndarray] = None

    def fit(self, X: np.ndarray) -> "IsolationForestAnomalyDetector":
        """Fits Isolation Forest strictly on training data."""
        X_arr = np.asarray(X, dtype=np.float32)
        self.model.fit(X_arr)

        # Record distribution baselines for feature deviation attribution
        self.training_medians = np.median(X_arr, axis=0)
        q75, q25 = np.percentile(X_arr, [75, 25], axis=0)
        self.training_iqrs = np.maximum(1e-4, q75 - q25)
        return self

    def score_samples(self, X: np.ndarray) -> np.ndarray:
        """
        Returns anomaly scores where higher values indicate more anomalous samples.
        Inverts scikit-learn's score_samples (which returns negative values).
        """
        X_arr = np.asarray(X, dtype=np.float32)
        raw_scores = self.model.score_samples(X_arr)
        # Invert: -raw_scores produces a positive metric where higher = more isolated / anomalous
        return -raw_scores.astype(np.float32)

    def explain_deviation(self, x: np.ndarray) -> Dict[str, float]:
        """Estimates per-feature contribution using robust z-score relative to training distribution."""
        if self.training_medians is None or self.training_iqrs is None:
            raise ValueError("Model must be fitted before explaining deviations.")

        x_arr = np.asarray(x, dtype=np.float32).ravel()
        deviations = {}
        for j, name in enumerate(self.feature_names):
            dev = float(np.abs(x_arr[j] - self.training_medians[j]) / self.training_iqrs[j])
            deviations[name] = round(dev, 4)
        return deviations

    def save(self, filepath: str) -> None:
        """Serializes Isolation Forest model and baseline metadata."""
        bundle = {
            "model": self.model,
            "n_estimators": self.n_estimators,
            "max_samples": self.max_samples,
            "contamination": self.contamination,
            "random_state": self.random_state,
            "operating_threshold": self.operating_threshold,
            "feature_names": self.feature_names,
            "training_medians": self.training_medians,
            "training_iqrs": self.training_iqrs,
        }
        joblib.dump(bundle, filepath)

    @classmethod
    def load(cls, filepath: str) -> "IsolationForestAnomalyDetector":
        """Deserializes detector from joblib bundle."""
        bundle = joblib.load(filepath)
        detector = cls(
            n_estimators=bundle["n_estimators"],
            max_samples=bundle["max_samples"],
            contamination=bundle["contamination"],
            random_state=bundle["random_state"],
        )
        detector.model = bundle["model"]
        detector.operating_threshold = bundle.get("operating_threshold")
        detector.feature_names = bundle.get("feature_names", NATIVE_FEATURE_NAMES)
        detector.training_medians = bundle.get("training_medians")
        detector.training_iqrs = bundle.get("training_iqrs")
        return detector


def load_and_extract_native_dataset(
    db_path: str,
    min_amount: float = 0.01,
    max_amount: float = 1000000.0,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
) -> Dict[str, Any]:
    """
    Connects to SQLite in read-only mode, extracts chronological native features
    with strict point-in-time state tracking (zero lookahead leakage), and splits
    into chronological Train / Validation / Held-Out folds.
    """
    db_uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(db_uri, uri=True)

    # 1. Fetch raw transaction records sorted monotonically by timestamp
    tx_query = f"""
        SELECT tx_id, user_id, user_name, card_masked, amount, currency,
               tx_timestamp, ip_address, location, device_hash, is_vpn_tor,
               bank, risk_score, verdict, dominant_threat, analyst_status
        FROM transactions
        ORDER BY tx_timestamp ASC
    """
    raw_df = pd.read_sql_query(tx_query, conn)
    profiles_df = pd.read_sql_query("SELECT * FROM user_profiles", conn)
    conn.close()

    total_raw_count = len(raw_df)

    # 2. Filter non-conforming test artifacts (e.g. $18.9T test injections)
    clean_mask = (raw_df["amount"] >= min_amount) & (raw_df["amount"] <= max_amount)
    dropped_artifact_count = int(np.sum(~clean_mask))
    clean_df = raw_df[clean_mask].copy().reset_index(drop=True)

    # Base registration profiles
    initial_profiles = {}
    for _, row in profiles_df.iterrows():
        initial_profiles[row["user_id"]] = {
            "trustedDeviceHash": row["trusted_device"],
            "primaryLocation": row["primary_location"],
        }

    # Running user state for strict point-in-time calculation (no lookahead)
    user_state: Dict[str, Dict[str, Any]] = {}
    feature_rows: List[np.ndarray] = []
    metadata_rows: List[Dict[str, Any]] = []

    for _, tx in clean_df.iterrows():
        u_id = tx["user_id"]
        t_ms = int(tx["tx_timestamp"])
        amt = float(tx["amount"])
        loc = tx["location"]

        if u_id not in user_state:
            init_p = initial_profiles.get(u_id, {})
            user_state[u_id] = {
                "amounts": [],
                "timestamps": [],
                "last_loc": init_p.get("primaryLocation"),
                "last_ts": None,
                "trusted_device": init_p.get("trustedDeviceHash"),
            }

        uh = user_state[u_id]

        # Historical parameters prior to current transaction
        n_prior = len(uh["amounts"])
        if n_prior > 0:
            hist_avg = float(np.mean(uh["amounts"]))
            std_dev = float(np.std(uh["amounts"]))
        else:
            hist_avg = None
            std_dev = None

        profile_context = {
            "historicalAverageAmount": hist_avg,
            "standardDeviation": std_dev,
            "transactionCount": n_prior,
            "trustedDeviceHash": uh["trusted_device"],
            "lastSeenLocation": uh["last_loc"],
            "lastSeenTimestamp": uh["last_ts"],
        }

        # Session timestamps strictly <= current timestamp within 60s
        recent_ts = [t for t in uh["timestamps"] if t >= t_ms - 60000] + [t_ms]

        tx_dict = {
            "amount": amt,
            "timestamp": t_ms,
            "vpnOrTor": bool(tx["is_vpn_tor"]),
            "deviceHash": tx["device_hash"],
            "location": loc,
            "cardMasked": tx["card_masked"],
        }

        vec = NativeFeatureExtractor.extract_vector(tx_dict, profile_context, recent_ts)
        is_valid, violations = NativeFeatureExtractor.validate_vector(vec)
        if not is_valid:
            raise ValueError(f"Feature vector invariant violated for tx {tx['tx_id']}: {violations}")

        feature_rows.append(vec)
        metadata_rows.append({
            "tx_id": tx["tx_id"],
            "user_id": u_id,
            "timestamp": t_ms,
            "amount": amt,
            "location": loc,
            "device_hash": tx["device_hash"],
            "is_vpn_tor": int(tx["is_vpn_tor"]),
            "heuristic_verdict": tx["verdict"],
            "heuristic_score": int(tx["risk_score"]),
            "heuristic_threat": tx["dominant_threat"],
            "analyst_status": tx["analyst_status"],
        })

        # Update point-in-time state after scoring
        uh["amounts"].append(amt)
        uh["timestamps"].append(t_ms)
        uh["last_loc"] = loc
        uh["last_ts"] = t_ms

    X = np.array(feature_rows, dtype=np.float32)
    n_usable = len(X)

    # 3. Chronological 70 / 15 / 15 Split
    n_train = int(n_usable * train_ratio)
    n_val = int(n_usable * val_ratio)
    n_test = n_usable - n_train - n_val

    X_train = X[:n_train]
    X_val = X[n_train:n_train + n_val]
    X_test = X[n_train + n_val:]

    meta_train = metadata_rows[:n_train]
    meta_val = metadata_rows[n_train:n_train + n_val]
    meta_test = metadata_rows[n_train + n_val:]

    return {
        "total_raw_count": total_raw_count,
        "dropped_artifact_count": dropped_artifact_count,
        "usable_count": n_usable,
        "partitions": {
            "train": {
                "X": X_train,
                "meta": meta_train,
                "count": len(X_train),
                "start_timestamp": meta_train[0]["timestamp"],
                "end_timestamp": meta_train[-1]["timestamp"],
            },
            "validation": {
                "X": X_val,
                "meta": meta_val,
                "count": len(X_val),
                "start_timestamp": meta_val[0]["timestamp"],
                "end_timestamp": meta_val[-1]["timestamp"],
            },
            "test": {
                "X": X_test,
                "meta": meta_test,
                "count": len(X_test),
                "start_timestamp": meta_test[0]["timestamp"],
                "end_timestamp": meta_test[-1]["timestamp"],
            },
        },
    }


def run_experiment(config_path: str = "configs/anomaly_experiments.yaml") -> Dict[str, Any]:
    """Executes the full Phase 6 anomaly experiment pipeline."""
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    print("=" * 70)
    print("SENTINEL AI ML — Phase 6: Native Anomaly-Detection Experiment")
    print("=" * 70)

    # 1. Ingest and extract
    db_path = cfg["data"]["database_path"]
    min_amt = cfg["data"]["cleaning"]["min_amount"]
    max_amt = cfg["data"]["cleaning"]["max_amount"]
    train_r = cfg["data"]["split"]["train_ratio"]
    val_r = cfg["data"]["split"]["val_ratio"]
    test_r = cfg["data"]["split"]["test_ratio"]

    print(f"Loading data from SQLite: {db_path}...")
    dataset = load_and_extract_native_dataset(
        db_path=db_path,
        min_amount=min_amt,
        max_amount=max_amt,
        train_ratio=train_r,
        val_ratio=val_r,
        test_ratio=test_r,
    )

    X_train = dataset["partitions"]["train"]["X"]
    X_val = dataset["partitions"]["validation"]["X"]
    X_test = dataset["partitions"]["test"]["X"]

    print(f"Raw SQLite transactions:     {dataset['total_raw_count']}")
    print(f"Dropped test-run artifacts:  {dataset['dropped_artifact_count']}")
    print(f"Total usable transactions:   {dataset['usable_count']}")
    print(f"Partition counts: Train={len(X_train)}, Val={len(X_val)}, Test={len(X_test)}")

    # 2. Train Model 1: Robust Statistical Anomaly Detector
    print("\n--- Fitting Model 1: Robust Statistical Distance Baseline ---")
    stat_cfg = cfg["models"]["robust_statistical"]
    stat_detector = RobustStatisticalAnomalyDetector(
        continuous_indices=cfg["features"]["continuous_indices"],
        discrete_indices=cfg["features"]["discrete_indices"],
        mad_multiplier=stat_cfg["mad_multiplier"],
        eps=stat_cfg["eps"],
        discrete_weights=stat_cfg["discrete_weights"],
    )

    t0 = time.perf_counter()
    stat_detector.fit(X_train)
    stat_train_time_ms = (time.perf_counter() - t0) * 1000.0

    # 3. Train Model 2: Isolation Forest Anomaly Detector
    print("--- Fitting Model 2: Scikit-Learn Isolation Forest ---")
    if_cfg = cfg["models"]["isolation_forest"]
    if_detector = IsolationForestAnomalyDetector(
        n_estimators=if_cfg["n_estimators"],
        max_samples=if_cfg["max_samples"],
        contamination=if_cfg["contamination"],
        random_state=if_cfg["random_state"],
        n_jobs=if_cfg["n_jobs"],
    )

    t0 = time.perf_counter()
    if_detector.fit(X_train)
    if_train_time_ms = (time.perf_counter() - t0) * 1000.0

    print(f"Model 1 Fit Time: {stat_train_time_ms:.2f} ms")
    print(f"Model 2 Fit Time: {if_train_time_ms:.2f} ms")

    # 4. Score all partitions
    stat_scores_train = stat_detector.score_samples(X_train)
    stat_scores_val = stat_detector.score_samples(X_val)
    stat_scores_test = stat_detector.score_samples(X_test)

    if_scores_train = if_detector.score_samples(X_train)
    if_scores_val = if_detector.score_samples(X_val)
    if_scores_test = if_detector.score_samples(X_test)

    # 5. Threshold Calibration on Validation Partition
    target_q = cfg["evaluation"]["primary_operating_point"]  # 0.01 (top 1% alert rate)
    stat_thresh_val = float(np.quantile(stat_scores_val, 1.0 - target_q))
    if_thresh_val = float(np.quantile(if_scores_val, 1.0 - target_q))

    stat_detector.operating_threshold = stat_thresh_val
    if_detector.operating_threshold = if_thresh_val

    # Secondary threshold at 5%
    stat_thresh_val_5pct = float(np.quantile(stat_scores_val, 0.95))
    if_thresh_val_5pct = float(np.quantile(if_scores_val, 0.95))

    # 6. Evaluate on Held-Out Test Partition with Frozen Validation Threshold
    stat_test_eval_1pct = evaluate_unsupervised_anomaly(
        stat_scores_test,
        threshold=stat_thresh_val,
        target_contamination=0.01,
        partition_name="held_out_test",
    )
    stat_test_eval_5pct = evaluate_unsupervised_anomaly(
        stat_scores_test,
        threshold=stat_thresh_val_5pct,
        target_contamination=0.05,
        partition_name="held_out_test",
    )

    if_test_eval_1pct = evaluate_unsupervised_anomaly(
        if_scores_test,
        threshold=if_thresh_val,
        target_contamination=0.01,
        partition_name="held_out_test",
    )
    if_test_eval_5pct = evaluate_unsupervised_anomaly(
        if_scores_test,
        threshold=if_thresh_val_5pct,
        target_contamination=0.05,
        partition_name="held_out_test",
    )

    # 7. Model Agreement / Overlap on Held-Out Test Partition
    stat_flagged_1pct = stat_scores_test >= stat_thresh_val
    if_flagged_1pct = if_scores_test >= if_thresh_val

    both_flagged_1pct = int(np.sum(stat_flagged_1pct & if_flagged_1pct))
    either_flagged_1pct = int(np.sum(stat_flagged_1pct | if_flagged_1pct))
    jaccard_similarity_1pct = (
        float(both_flagged_1pct / either_flagged_1pct) if either_flagged_1pct > 0 else 0.0
    )

    # Spearman rank correlation between anomaly scores
    rank_corr = float(pd.Series(stat_scores_test).corr(pd.Series(if_scores_test), method="spearman"))

    # 8. Feature Deviation Attribution on Top Outliers
    top_stat_idx = int(np.argmax(stat_scores_test))
    top_if_idx = int(np.argmax(if_scores_test))

    stat_top_explanation = stat_detector.explain_deviation(X_test[top_stat_idx])
    if_top_explanation = if_detector.explain_deviation(X_test[top_if_idx])

    # 9. Latency Benchmarking
    print("\n--- Running Latency Benchmarking (500 iterations) ---")
    stat_latency = benchmark_inference_latency(
        stat_detector.score_samples,
        X_test[0:1],
        n_warmup=cfg["evaluation"]["latency_benchmark"]["warmup_runs"],
        n_iterations=cfg["evaluation"]["latency_benchmark"]["timed_runs"],
    )
    if_latency = benchmark_inference_latency(
        if_detector.score_samples,
        X_test[0:1],
        n_warmup=cfg["evaluation"]["latency_benchmark"]["warmup_runs"],
        n_iterations=cfg["evaluation"]["latency_benchmark"]["timed_runs"],
    )

    # 10. Save Model Artifacts
    artifacts_dir = Path("artifacts")
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    stat_artifact_path = artifacts_dir / "robust_statistical_detector.json"
    if_artifact_path = artifacts_dir / "isolation_forest_detector.joblib"

    stat_detector.save(str(stat_artifact_path))
    if_detector.save(str(if_artifact_path))

    stat_size_bytes = stat_artifact_path.stat().st_size
    if_size_bytes = if_artifact_path.stat().st_size

    # Compile comprehensive experiment report
    report: Dict[str, Any] = {
        "experiment_name": cfg["experiment"]["name"],
        "experiment_version": cfg["experiment"]["version"],
        "experiment_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "data_provenance": {
            "source": "SQLite sentinel_fraud.db (read-only)",
            "classification": "Synthetic Simulation & Test-Harness Telemetry",
            "is_real_banking_traffic": False,
            "has_verified_external_fraud_labels": False,
            "total_raw_transactions": dataset["total_raw_count"],
            "dropped_test_artifacts": dataset["dropped_artifact_count"],
            "usable_transactions": dataset["usable_count"],
            "native_features_count": len(NATIVE_FEATURE_NAMES),
            "native_feature_names": NATIVE_FEATURE_NAMES,
            "partitions": {
                "train_count": len(X_train),
                "val_count": len(X_val),
                "test_count": len(X_test),
            },
            "temporal_range": {
                "train_start_ms": dataset["partitions"]["train"]["start_timestamp"],
                "train_end_ms": dataset["partitions"]["train"]["end_timestamp"],
                "test_start_ms": dataset["partitions"]["test"]["start_timestamp"],
                "test_end_ms": dataset["partitions"]["test"]["end_timestamp"],
            },
        },
        "technical_designation": "Controlled Anomaly-Detection Pipeline Smoke Test & Method Comparison",
        "scientific_honesty_statement": (
            "Anomaly scores denote multi-attribute distance from empirical baseline distributions, "
            "NOT verified fraud probabilities. Ground-truth chargeback labels are absent from SQLite telemetry; "
            "heuristic rule verdicts are deliberately excluded from model training and evaluation to prevent label contamination. "
            "PR-AUC, ROC-AUC, and Confusion Matrix metrics are explicitly marked uncomputable."
        ),
        "models": {
            "robust_statistical": {
                "model_name": "RobustStatisticalAnomalyDetector",
                "training_time_ms": round(stat_train_time_ms, 3),
                "artifact_size_bytes": stat_size_bytes,
                "validation_calibrated_threshold_1pct": round(stat_thresh_val, 4),
                "validation_calibrated_threshold_5pct": round(stat_thresh_val_5pct, 4),
                "score_distributions": {
                    "train": _compute_distribution(stat_scores_train),
                    "validation": _compute_distribution(stat_scores_val),
                    "held_out_test": _compute_distribution(stat_scores_test),
                },
                "held_out_evaluation_1pct": stat_test_eval_1pct,
                "held_out_evaluation_5pct": stat_test_eval_5pct,
                "latency_benchmark": stat_latency,
                "top_outlier_metadata": {
                    "test_index": top_stat_idx,
                    "tx_id": dataset["partitions"]["test"]["meta"][top_stat_idx]["tx_id"],
                    "anomaly_score": round(float(stat_scores_test[top_stat_idx]), 4),
                    "feature_deviations": stat_top_explanation,
                },
            },
            "isolation_forest": {
                "model_name": "IsolationForestAnomalyDetector",
                "training_time_ms": round(if_train_time_ms, 3),
                "artifact_size_bytes": if_size_bytes,
                "validation_calibrated_threshold_1pct": round(if_thresh_val, 4),
                "validation_calibrated_threshold_5pct": round(if_thresh_val_5pct, 4),
                "score_distributions": {
                    "train": _compute_distribution(if_scores_train),
                    "validation": _compute_distribution(if_scores_val),
                    "held_out_test": _compute_distribution(if_scores_test),
                },
                "held_out_evaluation_1pct": if_test_eval_1pct,
                "held_out_evaluation_5pct": if_test_eval_5pct,
                "latency_benchmark": if_latency,
                "top_outlier_metadata": {
                    "test_index": top_if_idx,
                    "tx_id": dataset["partitions"]["test"]["meta"][top_if_idx]["tx_id"],
                    "anomaly_score": round(float(if_scores_test[top_if_idx]), 4),
                    "feature_deviations": if_top_explanation,
                },
            },
        },
        "model_comparison": {
            "spearman_rank_correlation": round(rank_corr, 4),
            "held_out_flagged_overlap_1pct": {
                "stat_flagged_count": int(np.sum(stat_flagged_1pct)),
                "if_flagged_count": int(np.sum(if_flagged_1pct)),
                "concordant_flagged_count": both_flagged_1pct,
                "union_flagged_count": either_flagged_1pct,
                "jaccard_similarity": round(jaccard_similarity_1pct, 4),
            },
            "latency_comparison": {
                "stat_mean_ms": stat_latency["mean_latency_ms"],
                "if_mean_ms": if_latency["mean_latency_ms"],
                "stat_speedup_factor": round(if_latency["mean_latency_ms"] / stat_latency["mean_latency_ms"], 2)
                if stat_latency["mean_latency_ms"] > 0
                else 0.0,
            },
            "artifact_size_comparison": {
                "stat_kb": round(stat_size_bytes / 1024.0, 2),
                "if_kb": round(if_size_bytes / 1024.0, 2),
            },
        },
    }

    report_path = artifacts_dir / "anomaly_experiment_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"\nExperiment report successfully saved to: {report_path}")
    print(f"Artifact Robust Statistical: {stat_artifact_path} ({stat_size_bytes} bytes)")
    print(f"Artifact Isolation Forest:   {if_artifact_path} ({if_size_bytes} bytes)")
    print("=" * 70)
    return report


if __name__ == "__main__":
    run_experiment()
