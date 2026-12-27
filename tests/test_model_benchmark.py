"""Tests du benchmark de classification sur une partition test isolée."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from fishid.core.model_benchmark import evaluate_classification_dataset


class ModelBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "images" / "test" / "Poisson").mkdir(parents=True)
        (self.root / "images" / "test" / "Corail").mkdir(parents=True)
        (self.root / "manifest.json").write_text(json.dumps({
            "format": "vision-lab-dataset", "format_version": 1,
            "task": "classification", "dataset_name": "Dataset test",
        }), encoding="utf-8")
        first = self.root / "images" / "test" / "Poisson" / "a.png"
        second = self.root / "images" / "test" / "Corail" / "b.png"
        Image.fromarray(np.full((16, 16, 3), 20, dtype=np.uint8)).save(first)
        Image.fromarray(np.full((16, 16, 3), 200, dtype=np.uint8)).save(second)
        import hashlib
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        manifest["files_sha256"] = {
            "images/test/Poisson/a.png": hashlib.sha256(first.read_bytes()).hexdigest(),
            "images/test/Corail/b.png": hashlib.sha256(second.read_bytes()).hexdigest(),
        }
        (self.root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def tearDown(self):
        self.temporary.cleanup()

    def test_evaluates_test_split_and_returns_reproducible_metrics(self):
        progress = []
        def predictor(image):
            label = "Poisson" if int(image.mean()) < 100 else "Corail"
            return {"class_name": label, "confidence": 0.9}
        result = evaluate_classification_dataset(
            self.root, predictor,
            progress_callback=lambda current, total: progress.append((current, total)),
        )
        self.assertEqual(result["analysis"].evaluation_summary["accuracy"], 1.0)
        self.assertEqual(result["analysis"].evaluation_summary["n_samples"], 2)
        self.assertEqual(result["dataset"]["split"], "test")
        self.assertEqual(len(result["dataset"]["manifest_sha256"]), 64)
        self.assertEqual(progress[-1], (2, 2))
        self.assertGreater(result["latency"]["average_ms"], 0)

    def test_rejects_detection_dataset_and_non_test_split(self):
        predictor = lambda image: {"class_name": "Poisson", "confidence": 1.0}
        with self.assertRaisesRegex(ValueError, "exclusivement la partition test"):
            evaluate_classification_dataset(self.root, predictor, split="validation")
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        manifest["task"] = "detection"
        (self.root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "dataset de classification"):
            evaluate_classification_dataset(self.root, predictor)

    def test_rejects_modified_test_images(self):
        image = self.root / "images" / "test" / "Poisson" / "a.png"
        image.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "Somme de contrôle incorrecte"):
            evaluate_classification_dataset(self.root, lambda image: {"class_name": "Poisson"})

    def test_rejects_test_images_missing_from_manifest_hashes(self):
        manifest_path = self.root / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files_sha256"].pop("images/test/Poisson/a.png")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "ne protège pas toutes les images de test"):
            evaluate_classification_dataset(self.root, lambda image: {"class_name": "Poisson"})

    def test_detection_coco_benchmark_computes_map50(self):
        import hashlib
        import numpy as np
        from PIL import Image
        from types import SimpleNamespace
        from fishid.core.model_benchmark import evaluate_visionlab_dataset
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image_dir = root / "images" / "test"
            image_dir.mkdir(parents=True)
            image_path = image_dir / "fish.png"
            Image.fromarray(np.full((20, 20, 3), 100, dtype=np.uint8)).save(image_path)
            annotation_dir = root / "annotations"
            annotation_dir.mkdir()
            coco = {
                "images": [{"id": 1, "file_name": "images/test/fish.png", "width": 20, "height": 20}],
                "annotations": [{"id": 1, "image_id": 1, "category_id": 1, "bbox": [2, 2, 8, 8], "area": 64, "iscrowd": 0}],
                "categories": [{"id": 1, "name": "Poisson"}],
            }
            annotation_path = annotation_dir / "instances_test.json"
            annotation_path.write_text(json.dumps(coco), encoding="utf-8")
            manifest = {
                "format": "vision-lab-dataset", "format_version": 1,
                "task": "detection_coco", "dataset_name": "Poissons test",
                "files_sha256": {
                    "images/test/fish.png": hashlib.sha256(image_path.read_bytes()).hexdigest(),
                    "annotations/instances_test.json": hashlib.sha256(annotation_path.read_bytes()).hexdigest(),
                },
            }
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            detection = SimpleNamespace(class_name="Poisson", class_id=0,
                                        confidence=0.95, bbox=[2, 2, 10, 10])
            result = evaluate_visionlab_dataset(root, lambda frame: [detection])
            self.assertEqual(result["analysis"].evaluation_summary["map50"], 1.0)
            self.assertEqual(result["analysis"].evaluation_summary["n_samples"], 1)
            self.assertEqual(result["analysis"].classification_metrics.iloc[0]["ap50"], 1.0)

    def test_rejects_missing_predictions(self):
        result = evaluate_classification_dataset(self.root, lambda image: None)
        self.assertEqual(result["analysis"].evaluation_summary["accuracy"], 0.0)
        self.assertIn("__abstain__", result["dataset"]["class_names"])

    def test_detection_benchmark_rejects_unhashed_test_image(self):
        import hashlib
        import json
        import tempfile
        from pathlib import Path
        import numpy as np
        from PIL import Image
        from fishid.core.model_benchmark import evaluate_visionlab_dataset
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image_dir = root / "images" / "test"
            image_dir.mkdir(parents=True)
            image_path = image_dir / "fish.png"
            Image.fromarray(np.full((20, 20, 3), 100, dtype=np.uint8)).save(image_path)
            annotation_dir = root / "annotations"
            annotation_dir.mkdir()
            annotation_path = annotation_dir / "instances_test.json"
            annotation_path.write_text(json.dumps({
                "images": [{"id": 1, "file_name": "images/test/fish.png", "width": 20, "height": 20}],
                "annotations": [{"id": 1, "image_id": 1, "category_id": 1, "bbox": [2, 2, 8, 8]}],
                "categories": [{"id": 1, "name": "Poisson"}],
            }), encoding="utf-8")
            manifest = {
                "format": "vision-lab-dataset", "format_version": 1,
                "task": "detection_coco",
                "files_sha256": {
                    "annotations/instances_test.json": hashlib.sha256(annotation_path.read_bytes()).hexdigest(),
                },
            }
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ne protège pas l'image de test COCO"):
                evaluate_visionlab_dataset(root, lambda frame: [])

    def test_detection_maps_zero_based_second_class_id_to_second_coco_category(self):
        import hashlib
        import json
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        import numpy as np
        from PIL import Image
        from fishid.core.model_benchmark import evaluate_visionlab_dataset
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image_dir = root / "images" / "test"
            image_dir.mkdir(parents=True)
            image_path = image_dir / "fish.png"
            Image.fromarray(np.full((20, 20, 3), 100, dtype=np.uint8)).save(image_path)
            annotation_dir = root / "annotations"
            annotation_dir.mkdir()
            annotation_path = annotation_dir / "instances_test.json"
            annotation_path.write_text(json.dumps({
                "images": [{"id": 1, "file_name": "images/test/fish.png", "width": 20, "height": 20}],
                "annotations": [{"id": 1, "image_id": 1, "category_id": 2, "bbox": [2, 2, 8, 8]}],
                "categories": [
                    {"id": 1, "name": "Poisson"},
                    {"id": 2, "name": "Corail"},
                ],
            }), encoding="utf-8")
            manifest = {
                "format": "vision-lab-dataset", "format_version": 1,
                "task": "detection_coco",
                "files_sha256": {
                    "images/test/fish.png": hashlib.sha256(image_path.read_bytes()).hexdigest(),
                    "annotations/instances_test.json": hashlib.sha256(annotation_path.read_bytes()).hexdigest(),
                },
            }
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            detection = SimpleNamespace(class_name="", class_id=1, confidence=0.95, bbox=[2, 2, 10, 10])
            result = evaluate_visionlab_dataset(root, lambda frame: [detection])
            self.assertEqual(result["analysis"].evaluation_summary["map50"], 1.0)
            self.assertEqual(
                result["analysis"].classification_metrics.iloc[0]["class_name"], "Corail"
            )


if __name__ == "__main__":
    unittest.main()
