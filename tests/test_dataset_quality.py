"""Tests du contrôle qualité des annotations et sources d'images."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from fishid.core.dataset_quality import inspect_annotation_dataset


class DatasetQualityTests(unittest.TestCase):
    def test_reports_missing_images_and_invalid_boxes(self):
        with tempfile.TemporaryDirectory() as temporary:
            image_path = Path(temporary) / "frame.png"
            Image.new("RGB", (40, 30), "white").save(image_path)
            records = {
                "ok": {
                    "annotation_id": "ok", "source_image_path": str(image_path),
                    "class_crop_path": str(Path(temporary) / "missing_crop.png"),
                    "human_annotation": {"class_name": "Poisson", "status": "correct", "bbox": [1, 2, 20, 25]},
                },
                "bad_box": {
                    "annotation_id": "bad_box", "source_image_path": str(image_path),
                    "human_annotation": {"class_name": "Poisson", "status": "correct", "bbox": [-1, 2, 50, 25]},
                },
                "missing": {
                    "annotation_id": "missing", "source_image_path": str(Path(temporary) / "absent.png"),
                    "human_annotation": {"class_name": "Corail", "status": "missed_detection", "bbox": [1, 1, 10, 10]},
                },
            }
            result = inspect_annotation_dataset(records)
            summary = result["summary"]
            self.assertEqual(summary["total_annotations"], 3)
            self.assertEqual(summary["eligible_annotations"], 1)
            self.assertEqual(summary["missing_images"], 1)
            self.assertEqual(summary["invalid_boxes"], 1)
            self.assertEqual(summary["missing_crops"], 1)
            self.assertFalse(result["is_valid"])

    def test_detects_exact_duplicate_images_and_annotations(self):
        with tempfile.TemporaryDirectory() as temporary:
            first = Path(temporary) / "first.png"
            second = Path(temporary) / "second.png"
            Image.new("RGB", (20, 20), "white").save(first)
            second.write_bytes(first.read_bytes())
            records = {}
            for identifier, path in (("a", first), ("b", second)):
                records[identifier] = {
                    "annotation_id": identifier, "source_image_path": str(path),
                    "human_annotation": {"class_name": "Poisson", "status": "correct", "bbox": [1, 1, 10, 10]},
                }
            result = inspect_annotation_dataset(records)
            self.assertEqual(result["summary"]["duplicate_images"], 1)
            self.assertEqual(result["summary"]["duplicate_annotations"], 0)

    def test_false_positives_and_deleted_annotations_are_excluded_not_errors(self):
        records = {
            "fp": {"human_annotation": {"class_name": "Poisson", "status": "false_positive"}},
            "deleted": {"human_annotation": {"class_name": "Poisson", "status": "deleted"}},
        }
        result = inspect_annotation_dataset(records, hash_images=False)
        self.assertEqual(result["summary"]["excluded_annotations"], 2)
        self.assertTrue(result["is_valid"])


if __name__ == "__main__":
    unittest.main()
