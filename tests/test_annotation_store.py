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


    def test_annotation_revisions_are_kept_in_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((60, 80, 3), dtype=np.uint8)
            store = AnnotationStore(temporary)
            base = {
                "id": "prediction:history",
                "label": "Poisson",
                "human_label": "Poisson",
                "source": "prediction",
                "model_prediction": {"class_name": "Poisson", "confidence": 0.9},
            }
            first = store.save(
                session_prefix="s", frame_idx=2, timestamp_ms=200,
                frame=frame, annotation={**base, "bbox": [5, 5, 30, 30]},
            )
            second = store.save(
                session_prefix="s", frame_idx=2, timestamp_ms=200,
                frame=frame, annotation={**base, "bbox": [8, 7, 36, 34], "status": "box_error"},
            )
            history = store.load_history("prediction:history")
            self.assertEqual(len(history), 2)
            self.assertEqual([event["action"] for event in history], ["created", "updated"])
            self.assertEqual(history[0]["after"]["bbox"], [5.0, 5.0, 30.0, 30.0])
            self.assertEqual(history[1]["before"]["bbox"], [5.0, 5.0, 30.0, 30.0])
            self.assertEqual(history[1]["after"]["bbox"], [8.0, 7.0, 36.0, 34.0])
            self.assertEqual(second["revision"], 2)
            self.assertNotEqual(first["class_crop_path"], second["class_crop_path"])
            self.assertTrue(Path(first["class_crop_path"]).is_file())

    def test_restore_revision_creates_new_revision_and_keeps_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((60, 80, 3), dtype=np.uint8)
            store = AnnotationStore(temporary)
            base = {
                "id": "prediction:restore",
                "label": "Poisson",
                "human_label": "Poisson",
                "source": "prediction",
                "model_prediction": {"class_name": "Poisson", "confidence": 0.9},
            }
            store.save(
                session_prefix="s", frame_idx=5, timestamp_ms=500,
                frame=frame, annotation={**base, "bbox": [5, 5, 30, 30]},
            )
            store.save(
                session_prefix="s", frame_idx=5, timestamp_ms=500,
                frame=frame, annotation={**base, "bbox": [10, 10, 40, 40], "status": "box_error"},
            )

            restored = store.restore_revision("prediction:restore", 1)

            self.assertEqual(restored["bbox"], [5.0, 5.0, 30.0, 30.0])
            self.assertEqual(restored["revision"], 3)
            history = store.load_history("prediction:restore")
            self.assertEqual(len(history), 3)
            self.assertEqual(history[-1]["action"], "restored")
            self.assertEqual(history[-1]["restored_from_revision"], 1)
            self.assertEqual(history[-1]["before"]["bbox"], [10.0, 10.0, 40.0, 40.0])
            self.assertEqual(history[-1]["after"]["bbox"], [5.0, 5.0, 30.0, 30.0])


    def test_undo_and_redo_restore_states_without_erasing_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((60, 80, 3), dtype=np.uint8)
            store = AnnotationStore(temporary)
            base = {
                "id": "prediction:undo-redo",
                "label": "Poisson",
                "human_label": "Poisson",
                "source": "human",
                "status": "correct",
            }
            for box in ([5, 5, 30, 30], [8, 8, 35, 35], [10, 10, 40, 40]):
                store.save(
                    session_prefix="s", frame_idx=8, timestamp_ms=800,
                    frame=frame, annotation={**base, "bbox": box},
                )

            undone_once = store.undo("prediction:undo-redo")
            self.assertEqual(undone_once["bbox"], [8.0, 8.0, 35.0, 35.0])
            undone_twice = store.undo("prediction:undo-redo")
            self.assertEqual(undone_twice["bbox"], [5.0, 5.0, 30.0, 30.0])
            redone_once = store.redo("prediction:undo-redo")
            self.assertEqual(redone_once["bbox"], [8.0, 8.0, 35.0, 35.0])
            redone_twice = store.redo("prediction:undo-redo")
            self.assertEqual(redone_twice["bbox"], [10.0, 10.0, 40.0, 40.0])
            history = store.load_history("prediction:undo-redo")
            self.assertEqual(len(history), 7)
            self.assertEqual([event["action"] for event in history[-4:]],
                             ["undo", "undo", "redo", "redo"])

    def test_new_edit_after_undo_clears_redo_stack(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((60, 80, 3), dtype=np.uint8)
            store = AnnotationStore(temporary)
            base = {
                "id": "prediction:redo-clear", "label": "Poisson",
                "human_label": "Poisson", "source": "human",
            }
            store.save(session_prefix="s", frame_idx=9, timestamp_ms=900,
                       frame=frame, annotation={**base, "bbox": [5, 5, 30, 30]})
            store.save(session_prefix="s", frame_idx=9, timestamp_ms=900,
                       frame=frame, annotation={**base, "bbox": [8, 8, 35, 35]})
            store.undo("prediction:redo-clear")
            store.save(session_prefix="s", frame_idx=9, timestamp_ms=900,
                       frame=frame, annotation={**base, "bbox": [12, 12, 42, 42]})
            with self.assertRaisesRegex(ValueError, "rétablir"):
                store.redo("prediction:redo-clear")

    def test_restore_unknown_revision_fails_without_mutating_records(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = AnnotationStore(temporary)
            with self.assertRaises(KeyError):
                store.restore_revision("missing", 99)
            self.assertEqual(store.load_records(), {})

    def test_false_positive_is_archived_but_excluded_from_yolo_training(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((60, 80, 3), dtype=np.uint8)
            store = AnnotationStore(temporary)
            record = store.save(
                session_prefix="s", frame_idx=3, timestamp_ms=300,
                frame=frame, annotation={
                    "id": "prediction:false-positive",
                    "bbox": [5, 5, 30, 30],
                    "label": "Poisson",
                    "source": "prediction",
                    "status": "false_positive",
                    "model_prediction": {"class_name": "Poisson", "confidence": 0.9},
                },
            )
            self.assertIsNone(record["class_crop_path"])
            self.assertEqual(store.load_records()["prediction:false-positive"]["human_annotation"]["status"], "false_positive")
            yolo = store.labels_dir / "s" / "frame_00000003.txt"
            self.assertEqual(yolo.read_text(encoding="utf-8"), "")
            history = store.load_history("prediction:false-positive")
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0]["action"], "false_positive")

    def test_deleted_manual_annotation_is_archived_but_not_exported(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((60, 80, 3), dtype=np.uint8)
            store = AnnotationStore(temporary)
            record = store.save(
                session_prefix="s", frame_idx=4, timestamp_ms=400,
                frame=frame, annotation={
                    "id": "manual:deleted",
                    "bbox": [5, 5, 30, 30],
                    "label": "Déchet",
                    "source": "human",
                    "status": "deleted",
                },
            )
            self.assertIsNone(record["class_crop_path"])
            yolo = store.labels_dir / "s" / "frame_00000004.txt"
            self.assertEqual(yolo.read_text(encoding="utf-8"), "")
            self.assertEqual(store.load_history("manual:deleted")[0]["action"], "deleted")

    def test_restore_pre_deletion_revision_reactivates_manual_annotation(self):
        with tempfile.TemporaryDirectory() as temporary:
            frame = np.zeros((60, 80, 3), dtype=np.uint8)
            store = AnnotationStore(temporary)
            base = {
                "id": "manual:restore-deleted",
                "bbox": [5, 5, 30, 30],
                "label": "Poisson",
                "human_label": "Poisson",
                "source": "human",
                "status": "missed_detection",
            }
            store.save(
                session_prefix="s", frame_idx=6, timestamp_ms=600,
                frame=frame, annotation=base,
            )
            store.save(
                session_prefix="s", frame_idx=6, timestamp_ms=600,
                frame=frame, annotation={**base, "status": "deleted"},
            )

            restored = store.restore_revision("manual:restore-deleted", 1)

            self.assertEqual(restored["revision"], 3)
            self.assertEqual(restored["human_annotation"]["status"], "missed_detection")
            self.assertTrue(Path(restored["class_crop_path"]).is_file())
            yolo = store.labels_dir / "s" / "frame_00000006.txt"
            self.assertEqual(len(yolo.read_text(encoding="utf-8").strip().split()), 5)
            self.assertEqual(store.load_history("manual:restore-deleted")[-1]["action"], "restored")

if __name__ == "__main__":
    unittest.main()
