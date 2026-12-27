from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

from fishid.core.dataset_builder import (
    build_dataset_archive,
    extract_dataset_archive,
    inspect_dataset_archive,
)


class DatasetBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _reviews(self, count=6):
        records = {}
        for index in range(count):
            image_path = self.root / f"frame_{index}.png"
            Image.new("RGB", (100, 80), (index * 10, 80, 120)).save(image_path)
            records[f"prediction-{index}"] = {
                "prediction_id": f"prediction-{index}",
                "source_image_path": str(image_path),
                "frame_idx": index,
                "model_prediction": {
                    "class_name": "model-class",
                    "confidence": 0.73,
                    "bbox": [10, 10, 50, 50],
                },
                "human_annotation": {
                    "class_name": "plastic" if index % 2 else "can",
                    "bbox": [12, 11, 55, 58],
                    "status": "class_error" if index % 2 else "correct",
                },
                "reviewed_at": "2026-12-25T10:00:00+03:00",
            }
        records["uncertain"] = {
            "prediction_id": "uncertain",
            "source_image_path": str(self.root / "frame_0.png"),
            "human_annotation": {
                "class_name": "unknown",
                "bbox": [1, 1, 10, 10],
                "status": "uncertain",
            },
        }
        return records

    def test_build_classification_and_detection_archives(self):
        reviews = self._reviews()
        for task in ("classification", "detection"):
            with self.subTest(task=task):
                archive = self.root / f"{task}.zip"
                manifest = build_dataset_archive(
                    reviews,
                    str(archive),
                    dataset_name="Comoros field data",
                    task=task,
                    validation_ratio=0.2,
                    test_ratio=0.2,
                    seed=7,
                    license_name="CC BY 4.0",
                    research_metadata={"institution": "Université des Comores", "protocol": "Transect côtier"},
                )
                self.assertTrue(archive.is_file())
                self.assertEqual(manifest["format"], "vision-lab-dataset")
                self.assertEqual(manifest["task"], task)
                self.assertEqual(manifest["classes"], ["can", "plastic"])
                self.assertEqual(manifest["excluded_records"], 1)
                self.assertTrue(manifest["model_predictions_preserved"])
                self.assertEqual(manifest["research_metadata"]["institution"], "Université des Comores")
                self.assertEqual(manifest["research_metadata"]["protocol"], "Transect côtier")
                self.assertGreater(manifest["image_counts"]["train"], 0)
                self.assertGreater(manifest["annotation_counts"]["train"], 0)

                verified = inspect_dataset_archive(str(archive))
                self.assertEqual(verified["files_sha256"], manifest["files_sha256"])
                destination = self.root / f"imported_{task}"
                imported = extract_dataset_archive(str(archive), str(destination))
                self.assertEqual(imported["dataset_name"], "Comoros field data")
                self.assertTrue((destination / "manifest.json").is_file())
                self.assertTrue((destination / "annotations.json").is_file())
                if task == "detection":
                    self.assertTrue((destination / "data.yaml").is_file())
                    self.assertTrue(list((destination / "labels").rglob("*.txt")))
                else:
                    self.assertTrue(list((destination / "images").rglob("*.jpg")))

    def test_build_and_validate_coco_detection_archive(self):
        archive = self.root / "coco_detection.zip"
        manifest = build_dataset_archive(
            self._reviews(), str(archive), task="detection_coco",
            validation_ratio=0.2, test_ratio=0.2, seed=7,
        )
        self.assertEqual(manifest["task"], "detection_coco")
        self.assertTrue(inspect_dataset_archive(str(archive))["classes"])
        with zipfile.ZipFile(archive) as package:
            train = json.loads(package.read("annotations/instances_train.json").decode("utf-8"))
            self.assertTrue(train["images"])
            self.assertTrue(train["annotations"])
            self.assertEqual(train["categories"][0]["id"], 1)
            annotation = train["annotations"][0]
            self.assertEqual(len(annotation["bbox"]), 4)
            self.assertGreater(annotation["area"], 0)
            self.assertTrue(package.read(train["images"][0]["file_name"]))

    def test_dataset_split_is_grouped_by_source_frame(self):
        reviews = self._reviews(count=6)
        first = next(iter(reviews.values()))
        second = dict(first)
        second["prediction_id"] = "same-frame-second-object"
        second["human_annotation"] = {
            "class_name": "plastic",
            "bbox": [60, 10, 90, 60],
            "status": "correct",
        }
        reviews["same-frame-second-object"] = second

        archive = self.root / "grouped.zip"
        manifest = build_dataset_archive(
            reviews, str(archive), task="detection",
            validation_ratio=0.2, test_ratio=0.2, seed=7,
        )
        with zipfile.ZipFile(archive) as package:
            annotations = json.loads(package.read("annotations.json").decode("utf-8"))
        frame_splits = {
            row["split"] for row in annotations
            if row["frame_idx"] == first["frame_idx"]
        }
        self.assertEqual(len(frame_splits), 1)
        self.assertEqual(manifest["split_strategy"], "grouped_by_source_frame")

    def test_false_positive_is_excluded_from_training_data(self):
        reviews = self._reviews(count=3)
        reviews["false-positive"] = {
            "prediction_id": "false-positive",
            "source_image_path": str(self.root / "frame_0.png"),
            "frame_idx": 0,
            "human_annotation": {
                "class_name": "plastic",
                "bbox": [10, 10, 40, 40],
                "status": "false_positive",
            },
        }
        archive = self.root / "false_positive.zip"
        manifest = build_dataset_archive(
            reviews, str(archive), task="detection",
            validation_ratio=0.0, test_ratio=0.0,
        )
        self.assertEqual(manifest["excluded_records"], 2)
        with zipfile.ZipFile(archive) as package:
            annotations = json.loads(package.read("annotations.json").decode("utf-8"))
        self.assertNotIn("false-positive", {row["prediction_id"] for row in annotations})

    def test_manual_missed_detection_is_included(self):
        reviews = self._reviews(count=3)
        source = str(self.root / "frame_0.png")
        reviews["manual-missed"] = {
            "prediction_id": "manual-missed",
            "source_image_path": source,
            "frame_idx": 0,
            "model_prediction": {"class_name": "Non détecté", "confidence": 0.0, "bbox": []},
            "human_annotation": {
                "class_name": "glass",
                "bbox": [60, 10, 90, 60],
                "status": "missed_detection",
            },
        }
        archive = self.root / "missed.zip"
        manifest = build_dataset_archive(
            reviews, str(archive), task="detection",
            validation_ratio=0.0, test_ratio=0.0,
        )
        self.assertIn("glass", manifest["classes"])
        with zipfile.ZipFile(archive) as package:
            annotations = json.loads(package.read("annotations.json").decode("utf-8"))
        missed = [row for row in annotations if row["prediction_id"] == "manual-missed"]
        self.assertEqual(len(missed), 1)
        self.assertEqual(missed[0]["class_name"], "glass")

    def test_rejects_empty_or_unreviewed_data(self):
        archive = self.root / "empty.zip"
        with self.assertRaisesRegex(ValueError, "Aucune annotation humaine"):
            build_dataset_archive(
                {"x": {"human_annotation": {"status": "uncertain"}}},
                str(archive),
            )

    def test_rejects_path_traversal_archive(self):
        archive = self.root / "unsafe.zip"
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("../outside.txt", "unsafe")
            package.writestr("manifest.json", json.dumps({
                "format": "vision-lab-dataset",
                "format_version": 1,
                "files_sha256": {},
            }))
        with self.assertRaisesRegex(ValueError, "chemin de fichier dangereux"):
            inspect_dataset_archive(str(archive))


if __name__ == "__main__":
    unittest.main()
