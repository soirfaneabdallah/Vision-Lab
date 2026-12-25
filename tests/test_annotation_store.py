import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from fishid.core.annotation_store import AnnotationStore

class AnnotationStoreTests(unittest.TestCase):
    def test_saves_frame_coordinates_yolo_and_class_crop(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((100, 200, 3), dtype=np.uint8)
            frame[10:60, 20:90] = (10, 120, 240)
            store = AnnotationStore(temporary)
            record = store.save(
                session_prefix="test-session", frame_idx=12, timestamp_ms=400,
                frame=frame, annotation={
                    "id": "manual:one", "bbox": [20, 10, 90, 60],
                    "label": "Poisson", "human_label": "Poisson",
                    "source": "human", "status": "missed_detection",
                },
            )
            self.assertTrue(Path(record["source_image_path"]).is_file())
            self.assertTrue(Path(record["class_crop_path"]).is_file())
            self.assertEqual(record["human_annotation"]["bbox"], [20.0, 10.0, 90.0, 60.0])
            frame_json = store.frames_dir / "test-session" / "frame_00000012.json"
            self.assertIn("manual:one", json.loads(frame_json.read_text(encoding="utf-8")))
            yolo = store.labels_dir / "test-session" / "frame_00000012.txt"
            self.assertEqual(len(yolo.read_text(encoding="utf-8").strip().split()), 5)
            self.assertIn("Poisson", json.loads(store.class_map_path.read_text(encoding="utf-8")))

    def test_updates_class_without_losing_original_prediction(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((50, 80, 3), dtype=np.uint8)
            store = AnnotationStore(temporary)
            record = store.save(
                session_prefix="s", frame_idx=1, timestamp_ms=0, frame=frame,
                annotation={
                    "id": "prediction:1", "bbox": [5, 5, 30, 30],
                    "label": "Déchet", "human_label": "Déchet",
                    "source": "prediction",
                    "model_prediction": {"class_name": "Poisson", "confidence": 0.9},
                },
            )
            self.assertEqual(record["model_prediction"]["class_name"], "Poisson")
            self.assertEqual(record["human_annotation"]["class_name"], "Déchet")
            self.assertEqual(len(store.load_records()), 1)

if __name__ == "__main__":
    unittest.main()
