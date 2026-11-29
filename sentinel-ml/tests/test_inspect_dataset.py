"""
Unit tests for Dataset Inspection Utility.
"""

import unittest
import tempfile
from pathlib import Path
from src.data.inspect_dataset import inspect_dataset, EXPECTED_FILES


class TestInspectDataset(unittest.TestCase):
    def test_inspect_dataset_missing_files(self):
        """Verify that inspector handles non-existent or empty directories cleanly."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            report_file = tmp_path / "summary.json"

            result = inspect_dataset(tmp_path, report_file)

            self.assertFalse(result["all_files_present"])
            self.assertEqual(len(result["files_status"]), len(EXPECTED_FILES))
            for key in EXPECTED_FILES:
                self.assertFalse(result["files_status"][key]["present"])
                self.assertEqual(result["files_status"][key]["size_bytes"], 0)

            self.assertGreater(len(result["schema_validation"]["issues"]), 0)
            self.assertTrue(report_file.exists())


if __name__ == "__main__":
    unittest.main()

