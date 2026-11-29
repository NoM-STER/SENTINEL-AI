"""
SENTINEL AI ML — Feature Preprocessing Pipeline
Provides robust, leak-free preprocessing for IEEE-CIS transaction and identity data:
- Left-joins identity data without row multiplication
- Excludes TransactionID and target column isFraud from model features
- Fits all encoders, category vocabularies, and statistics strictly on the training partition
- Handles missing and previously unseen categorical values consistently
- Enforces deterministic feature ordering for training and production inference
"""

import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Set
import numpy as np
import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("SentinelPreprocessor")

TARGET_COLUMN = "isFraud"
ID_COLUMN = "TransactionID"
TIME_COLUMN = "TransactionDT"


def normalize_identity_columns(id_df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalizes identity table column names (e.g., test set uses 'id-01' instead of 'id_01').
    """
    df = id_df.copy()
    rename_map = {}
    for col in df.columns:
        if col.startswith("id-"):
            rename_map[col] = col.replace("-", "_")
    if rename_map:
        df = df.rename(columns=rename_map)
    return df


def merge_transaction_and_identity(
    tx_df: pd.DataFrame,
    id_df: Optional[pd.DataFrame],
    id_col: str = ID_COLUMN
) -> pd.DataFrame:
    """
    Left-joins identity data onto transaction data using TransactionID.
    Guarantees that transaction rows are NEVER multiplied.
    """
    if id_df is None or len(id_df) == 0:
        return tx_df.copy()

    # Normalize identity column names (e.g. id-01 -> id_01)
    normalized_id = normalize_identity_columns(id_df)

    if id_col not in tx_df.columns:
        raise ValueError(f"Join key '{id_col}' missing from transactions dataframe.")
    if id_col not in normalized_id.columns:
        raise ValueError(f"Join key '{id_col}' missing from identity dataframe.")

    # Guard against row multiplication: identity table must have unique keys
    dup_keys = normalized_id[id_col].duplicated().sum()
    if dup_keys > 0:
        logger.warning("Found %d duplicate keys in identity table. Deduplicating by first record...", dup_keys)
        normalized_id = normalized_id.drop_duplicates(subset=[id_col], keep="first")

    initial_tx_count = len(tx_df)
    merged_df = pd.merge(tx_df, normalized_id, on=id_col, how="left")

    if len(merged_df) != initial_tx_count:
        raise RuntimeError(
            f"Join integrity violation! Initial rows: {initial_tx_count}, Joined rows: {len(merged_df)}"
        )

    return merged_df


class SentinelPreprocessor:
    """
    Leak-free feature preprocessor for tabular fraud detection.
    Fits category encodings and distributions strictly on the training partition.
    """

    def __init__(
        self,
        target_col: str = TARGET_COLUMN,
        id_col: str = ID_COLUMN,
        time_col: str = TIME_COLUMN,
        add_time_features: bool = True,
        drop_raw_time_col: bool = True,
        unseen_category_code: int = -1,
        missing_category_code: int = -2,
        categorical_columns: Optional[List[str]] = None,
    ):
        self.target_col = target_col
        self.id_col = id_col
        self.time_col = time_col
        self.add_time_features = add_time_features
        self.drop_raw_time_col = drop_raw_time_col
        self.unseen_category_code = unseen_category_code
        self.missing_category_code = missing_category_code
        self.explicit_categorical_cols = categorical_columns

        # Fitted state
        self.is_fitted: bool = False
        self.feature_names_: List[str] = []
        self.categorical_cols_: List[str] = []
        self.numeric_cols_: List[str] = []
        self.category_maps_: Dict[str, Dict[str, int]] = {}
        self.numeric_medians_: Dict[str, float] = {}

    def _engineer_time_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Derives cyclic time features from TransactionDT without lookahead."""
        out = df.copy()
        if self.time_col in out.columns:
            # TransactionDT is in seconds from a reference point
            dt_seconds = out[self.time_col]
            if self.add_time_features:
                out["dt_hour_of_day"] = (dt_seconds // 3600) % 24
                out["dt_day_of_week"] = (dt_seconds // 86400) % 7
            if self.drop_raw_time_col:
                out = out.drop(columns=[self.time_col])
        return out

    def fit(self, df: pd.DataFrame, y: Optional[pd.Series] = None) -> "SentinelPreprocessor":
        """
        Fits categorical encoders and tracks numerical distributions strictly on training data.
        Ensures neither target_col nor id_col are treated as features.
        """
        logger.info("Fitting preprocessor on training partition (%d rows)...", len(df))

        # 1. Feature separation
        working_df = df.copy()
        cols_to_drop = []
        if self.id_col in working_df.columns:
            cols_to_drop.append(self.id_col)
        if self.target_col in working_df.columns:
            cols_to_drop.append(self.target_col)

        if cols_to_drop:
            working_df = working_df.drop(columns=cols_to_drop)

        # 2. Time features
        working_df = self._engineer_time_features(working_df)

        # 3. Identify column types
        if self.explicit_categorical_cols is not None:
            cat_candidates = [c for c in self.explicit_categorical_cols if c in working_df.columns]
        else:
            cat_candidates = working_df.select_dtypes(include=["object", "category", "string"]).columns.tolist()

        self.categorical_cols_ = sorted(cat_candidates)
        self.numeric_cols_ = sorted([c for c in working_df.columns if c not in self.categorical_cols_])

        # Deterministic feature ordering
        self.feature_names_ = sorted(self.categorical_cols_ + self.numeric_cols_)

        # 4. Build category maps strictly from training rows
        self.category_maps_ = {}
        for col in self.categorical_cols_:
            series = working_df[col].dropna().astype(str)
            # Order categories by descending frequency, then alphabetically for determinism
            value_counts = series.value_counts()
            sorted_categories = sorted(value_counts.index.tolist(), key=lambda v: (-value_counts[v], v))
            mapping = {val: idx for idx, val in enumerate(sorted_categories)}
            self.category_maps_[col] = mapping

        # 5. Track numerical medians on training rows
        self.numeric_medians_ = {}
        for col in self.numeric_cols_:
            median_val = working_df[col].median(skipna=True)
            self.numeric_medians_[col] = float(median_val) if not np.isnan(median_val) else 0.0

        self.is_fitted = True
        logger.info(
            "Preprocessor fitted: %d total features (%d categorical, %d numerical).",
            len(self.feature_names_), len(self.categorical_cols_), len(self.numeric_cols_)
        )
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Transforms input dataframe into model feature matrix:
        - Drops ID and target columns
        - Applies fitted categorical mappings with unseen category handling
        - Guarantees exact feature names and deterministic column ordering
        """
        if not self.is_fitted:
            raise RuntimeError("Preprocessor must be fitted on training data before transform().")

        working_df = df.copy()

        # Exclude ID and target
        drop_cols = [c for c in [self.id_col, self.target_col] if c in working_df.columns]
        if drop_cols:
            working_df = working_df.drop(columns=drop_cols)

        # Time features
        working_df = self._engineer_time_features(working_df)

        result_dict: Dict[str, np.ndarray] = {}

        # 1. Process Categorical Columns
        for col in self.categorical_cols_:
            mapping = self.category_maps_.get(col, {})
            if col in working_df.columns:
                series = working_df[col]
                # Fast vectorized category mapping
                cat_encoded = np.full(len(working_df), np.nan, dtype=np.float32)

                # Identify non-null values
                not_null_mask = series.notnull()
                if not_null_mask.any():
                    str_vals = series[not_null_mask].astype(str).values
                    # Map known categories
                    encoded_vals = np.array([mapping.get(val, self.unseen_category_code) for val in str_vals], dtype=np.float32)
                    cat_encoded[not_null_mask.values] = encoded_vals

                result_dict[col] = cat_encoded
            else:
                # Missing feature column
                result_dict[col] = np.full(len(working_df), np.nan, dtype=np.float32)

        # 2. Process Numerical Columns
        for col in self.numeric_cols_:
            if col in working_df.columns:
                result_dict[col] = pd.to_numeric(working_df[col], errors="coerce").values.astype(np.float32)
            else:
                result_dict[col] = np.full(len(working_df), np.nan, dtype=np.float32)

        # 3. Assemble in strict deterministic feature order
        result_df = pd.DataFrame(result_dict, columns=self.feature_names_, index=df.index)
        return result_df

    def fit_transform(self, df: pd.DataFrame) -> pd.DataFrame:
        """Fits on training data and returns transformed feature matrix."""
        return self.fit(df).transform(df)

    def extract_target(self, df: pd.DataFrame) -> Optional[pd.Series]:
        """Safely extracts target column if present, returning None if missing."""
        if self.target_col in df.columns:
            return df[self.target_col].copy()
        return None

    def save_state(self, filepath: Path):
        """Serializes preprocessor configuration and fitted state to a JSON file."""
        state = {
            "target_col": self.target_col,
            "id_col": self.id_col,
            "time_col": self.time_col,
            "add_time_features": self.add_time_features,
            "drop_raw_time_col": self.drop_raw_time_col,
            "unseen_category_code": self.unseen_category_code,
            "missing_category_code": self.missing_category_code,
            "feature_names_": self.feature_names_,
            "categorical_cols_": self.categorical_cols_,
            "numeric_cols_": self.numeric_cols_,
            "category_maps_": self.category_maps_,
            "numeric_medians_": self.numeric_medians_,
        }
        filepath.parent.mkdir(parents=True, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        logger.info("Saved preprocessor state to %s", filepath)

    @classmethod
    def load_state(cls, filepath: Path) -> "SentinelPreprocessor":
        """Loads fitted preprocessor state from a JSON file."""
        with open(filepath, "r", encoding="utf-8") as f:
            state = json.load(f)

        preprocessor = cls(
            target_col=state["target_col"],
            id_col=state["id_col"],
            time_col=state["time_col"],
            add_time_features=state["add_time_features"],
            drop_raw_time_col=state["drop_raw_time_col"],
            unseen_category_code=state["unseen_category_code"],
            missing_category_code=state["missing_category_code"],
        )
        preprocessor.feature_names_ = state["feature_names_"]
        preprocessor.categorical_cols_ = state["categorical_cols_"]
        preprocessor.numeric_cols_ = state["numeric_cols_"]
        preprocessor.category_maps_ = state["category_maps_"]
        preprocessor.numeric_medians_ = state["numeric_medians_"]
        preprocessor.is_fitted = True
        return preprocessor
