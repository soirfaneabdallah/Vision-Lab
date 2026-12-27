"""Tests du worker Active Learning de l'atelier de datasets."""
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from fishid.ui.dataset_studio import ActiveLearningWorker


class ActiveLearningWorkerTests(unittest.TestCase):
    def test_worker_predicts_images_and_reports_unreadable_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cv2.imwrite(str(root / "fish.jpg"), np.zeros((24, 24, 3), dtype=np.uint8))
            (root / "broken.jpg").write_text("not an image", encoding="utf-8")
            worker = ActiveLearningWorker(
                root,
                lambda image: {"class_name": "Poisson", "confidence": 0.42},
            )
            completed, failed = [], []
            worker.completed.connect(completed.append)
            worker.failed.connect(failed.append)

            worker.run()

            self.assertFalse(failed)
            self.assertEqual(len(completed), 1)
            self.assertEqual(len(completed[0]["samples"]), 1)
            self.assertEqual(completed[0]["samples"][0]["sample_id"], "fish.jpg")
            self.assertEqual(completed[0]["samples"][0]["predicted_class"], "Poisson")
            self.assertEqual(len(completed[0]["skipped_images"]), 1)

    def test_worker_accepts_external_predicted_class_field(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cv2.imwrite(str(root / "external.jpg"), np.zeros((24, 24, 3), dtype=np.uint8))
            worker = ActiveLearningWorker(
                root,
                lambda image: {
                    "predicted_class": "Thon",
                    "confidence": 0.81,
                    "probabilities": [0.81, 0.19],
                },
            )
            completed, failed = [], []
            worker.completed.connect(completed.append)
            worker.failed.connect(failed.append)

            worker.run()

            self.assertFalse(failed)
            sample = completed[0]["samples"][0]
            self.assertEqual(sample["predicted_class"], "Thon")
            self.assertEqual(sample["confidence"], 0.81)
            self.assertEqual(sample["probabilities"], [0.81, 0.19])

    def test_worker_accepts_y_pred_field(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cv2.imwrite(str(root / "external.jpg"), np.zeros((24, 24, 3), dtype=np.uint8))
            worker = ActiveLearningWorker(
                root, lambda image: {"y_pred": "Corail", "confidence": 0.73}
            )
            completed, failed = [], []
            worker.completed.connect(completed.append)
            worker.failed.connect(failed.append)

            worker.run()

            self.assertFalse(failed)
            self.assertEqual(completed[0]["samples"][0]["predicted_class"], "Corail")

    def test_worker_reports_empty_or_unreadable_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            (Path(temporary) / "broken.png").write_text("invalid", encoding="utf-8")
            worker = ActiveLearningWorker(temporary, lambda image: {"class_name": "Poisson", "confidence": 0.9})
            failed = []
            worker.failed.connect(failed.append)
            worker.run()
            self.assertEqual(len(failed), 1)
            self.assertIn("Aucune image n'a pu être évaluée", failed[0])


if __name__ == "__main__":
    unittest.main()
