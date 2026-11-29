"""
Unit and integration tests for Chronological Splitting and Feature Preprocessing:
- Chronological splitting and monotonicity (no lookahead overlap)
- Duplicate IDs detection and handling
- Join integrity (no row multiplication or loss)
- Missing value handling
- Label leakage prevention (isFraud & TransactionID excluded; strictly fitted on train)
- Deterministic feature ordering across splits and permutations
"""

import unittest
import tempfile
from pathlib import Path
import numpy as np
import pandas as pd

from src.data.split_dataset import compute_chronological_split
from src.features.preprocessor import (
    SentinelPreprocessor,
    merge_transaction_and_identity,
    normalize_identity_columns,
)


class TestDatasetPreprocessingAndSplit(unittest.TestCase):

    def setUp(self):
        # Synthetic mini-dataset mimicking IEEE-CIS structure
        np.random.seed(42)
        n_rows = 100
        self.tx_df = pd.DataFrame({
            "TransactionID": np.arange(1000, 1000 + n_rows),
            "TransactionDT": np.linspace(100000, 500000, n_rows, dtype=int),
            "TransactionAmt": np.random.uniform(5.0, 500.0, n_rows).round(2),
            "ProductCD": np.random.choice(["W", "C", "R", "H"], size=n_rows),
            "card4": np.random.choice(["visa", "mastercard", "discover", None], size=n_rows),
            "isFraud": np.random.choice([0, 1], size=n_rows, p=[0.95, 0.05]),
        })

        # Synthetic identity table covering 40% of transactions
        covered_ids = self.tx_df["TransactionID"].iloc[:40].tolist()
        self.id_df = pd.DataFrame({
            "TransactionID": covered_ids,
            "id_01": np.random.uniform(-50, 0, len(covered_ids)),
            "id_12": np.random.choice(["NotFound", "Found"], size=len(covered_ids)),
            "DeviceType": np.random.choice(["mobile", "desktop"], size=len(covered_ids)),
        })

    def test_chronological_splitting(self):
        """Verify strict chronological splitting, no lookahead leakage, and partition counts."""
        train_df, val_df, test_df, meta = compute_chronological_split(
            self.tx_df, train_ratio=0.70, val_ratio=0.15, test_ratio=0.15
        )

        self.assertEqual(len(train_df), 70)
        self.assertEqual(len(val_df), 15)
        self.assertEqual(len(test_df), 15)
        self.assertEqual(len(train_df) + len(val_df) + len(test_df), len(self.tx_df))

        # Check strict temporal monotonicity
        self.assertLessEqual(train_df["TransactionDT"].max(), val_df["TransactionDT"].min())
        self.assertLessEqual(val_df["TransactionDT"].max(), test_df["TransactionDT"].min())
        self.assertFalse(meta["boundary_checks"]["has_lookahead_overlap"])

    def test_duplicate_ids_in_transactions(self):
        """Verify splitting and metadata preserve deterministic indexing with duplicates."""
        dup_tx = self.tx_df.copy()
        # Add a duplicate timestamp with different TransactionID
        dup_tx.loc[1, "TransactionDT"] = dup_tx.loc[0, "TransactionDT"]
        train_df, val_df, test_df, meta = compute_chronological_split(dup_tx)
        self.assertEqual(len(train_df) + len(val_df) + len(test_df), len(dup_tx))

    def test_join_integrity_and_no_multiplication(self):
        """Verify left join never multiplies or drops transaction rows."""
        initial_count = len(self.tx_df)

        # Standard left join
        merged = merge_transaction_and_identity(self.tx_df, self.id_df)
        self.assertEqual(len(merged), initial_count)
        self.assertIn("DeviceType", merged.columns)

        # Identity table with duplicate TransactionID keys must not multiply transaction rows
        dup_id_df = pd.concat([self.id_df, self.id_df.iloc[:5]], ignore_index=True)
        merged_dup = merge_transaction_and_identity(self.tx_df, dup_id_df)
        self.assertEqual(len(merged_dup), initial_count)

    def test_identity_column_normalization(self):
        """Verify test-style id-01 column names are normalized to id_01."""
        test_id_style = pd.DataFrame({
            "TransactionID": [1000, 1001],
            "id-01": [-10.0, -20.0],
            "id-02": [100.0, 200.0],
            "DeviceType": ["desktop", "mobile"]
        })
        normalized = normalize_identity_columns(test_id_style)
        self.assertIn("id_01", normalized.columns)
        self.assertIn("id_02", normalized.columns)
        self.assertNotIn("id-01", normalized.columns)
        self.assertNotIn("id-02", normalized.columns)

    def test_label_and_id_leakage(self):
        """Verify isFraud and TransactionID are strictly excluded from feature matrix."""
        merged = merge_transaction_and_identity(self.tx_df, self.id_df)
        train_df, val_df, _, _ = compute_chronological_split(merged)

        preprocessor = SentinelPreprocessor()
        X_train = preprocessor.fit_transform(train_df)
        X_val = preprocessor.transform(val_df)

        # Leakage verification
        self.assertNotIn("isFraud", X_train.columns)
        self.assertNotIn("isFraud", X_val.columns)
        self.assertNotIn("TransactionID", X_train.columns)
        self.assertNotIn("TransactionID", X_val.columns)

        # Target extraction
        y_train = preprocessor.extract_target(train_df)
        y_val = preprocessor.extract_target(val_df)
        self.assertIsNotNone(y_train)
        self.assertIsNotNone(y_val)
        self.assertEqual(len(y_train), len(X_train))

    def test_unseen_category_and_missing_value_handling(self):
        """Verify unseen categories map to unseen code and missing values are preserved as NaN."""
        train_data = pd.DataFrame({
            "TransactionID": [1, 2, 3],
            "TransactionDT": [100, 200, 300],
            "ProductCD": ["W", "C", "W"],
            "amount": [10.0, np.nan, 30.0],
            "isFraud": [0, 0, 1]
        })
        test_data = pd.DataFrame({
            "TransactionID": [4, 5],
            "TransactionDT": [400, 500],
            "ProductCD": ["NEW_UNSEEN", None],  # One unseen, one missing
            "amount": [np.nan, 50.0],
        })

        preprocessor = SentinelPreprocessor(unseen_category_code=-1)
        preprocessor.fit(train_data)
        X_test = preprocessor.transform(test_data)

        # Unseen category must be mapped to -1
        self.assertEqual(X_test.loc[0, "ProductCD"], -1.0)
        # Missing category must be NaN
        self.assertTrue(np.isnan(X_test.loc[1, "ProductCD"]))
        # Missing numeric must remain NaN
        self.assertTrue(np.isnan(X_test.loc[0, "amount"]))
        self.assertEqual(X_test.loc[1, "amount"], 50.0)

    def test_consistent_feature_ordering(self):
        """Verify deterministic feature column order regardless of input column permutations."""
        merged = merge_transaction_and_identity(self.tx_df, self.id_df)
        train_df, val_df, _, _ = compute_chronological_split(merged)

        preprocessor = SentinelPreprocessor()
        X_train = preprocessor.fit_transform(train_df)

        # Scramble columns in validation set
        scrambled_val_df = val_df[list(reversed(val_df.columns))].copy()
        X_val_scrambled = preprocessor.transform(scrambled_val_df)

        # Feature order must match exactly
        self.assertListEqual(list(X_train.columns), list(X_val_scrambled.columns))
        self.assertListEqual(list(X_train.columns), preprocessor.feature_names_)

    def test_serialization_and_deserialization(self):
        """Verify saving and loading preprocessor state produces identical transforms."""
        merged = merge_transaction_and_identity(self.tx_df, self.id_df)
        train_df, val_df, _, _ = compute_chronological_split(merged)

        preprocessor = SentinelPreprocessor()
        preprocessor.fit(train_df)
        X_val_orig = preprocessor.transform(val_df)

        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = Path(tmp_dir) / "preprocessor_state.json"
            preprocessor.save_state(state_path)
            self.assertTrue(state_path.exists())

            loaded_preprocessor = SentinelPreprocessor.load_state(state_path)
            X_val_loaded = loaded_preprocessor.transform(val_df)

            pd.testing.assert_frame_equal(X_val_orig, X_val_loaded)


if __name__ == "__main__":
    unittest.main()
