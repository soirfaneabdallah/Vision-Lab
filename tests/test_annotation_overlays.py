"""Tests de synchronisation des overlays avec la frame et les corrections."""
import unittest
from types import SimpleNamespace

from fishid.core.annotation_overlays import build_frame_overlays, detections_for_frame


class AnnotationOverlayTests(unittest.TestCase):

    def test_playing_uses_only_current_detections_and_clears_previous_frame(self):
        previous = SimpleNamespace(frame_idx=3, prediction_id="old")
        current = SimpleNamespace(frame_idx=4, prediction_id="current")
        self.assertEqual(
            detections_for_frame([previous], [current], 4, is_playing=True),
            [current],
        )
        self.assertEqual(
            detections_for_frame([previous], [previous], 4, is_playing=True),
            [],
        )

    def test_paused_navigation_can_recover_detections_from_history(self):
        previous = SimpleNamespace(frame_idx=3, prediction_id="old")
        current = SimpleNamespace(frame_idx=4, prediction_id="current")
        self.assertEqual(
            detections_for_frame([previous, current], [previous], 4, is_playing=False),
            [current],
        )

    def test_frame_filters_predictions_and_replaces_corrected_boxes(self):
        detections = [
            SimpleNamespace(frame_idx=4, prediction_id="pred-a", class_name="Poisson"),
            SimpleNamespace(frame_idx=4, prediction_id="pred-b", class_name="Corail"),
            SimpleNamespace(frame_idx=5, prediction_id="pred-c", class_name="Poisson"),
        ]
        records = {
            "a": {
                "annotation_id": "a", "prediction_id": "pred-a",
                "session_prefix": "session-1", "frame_idx": 4,
                "bbox": [10, 10, 30, 30], "timestamp_ms": 100,
                "frame_width": 100, "frame_height": 100,
                "source_image_path": "frame-a.jpg",
                "model_prediction": {"class_name": "Poisson", "confidence": 0.8},
                "human_annotation": {
                    "class_name": "Corail", "bbox": [12, 12, 34, 34],
                    "status": "class_error", "class_origin": "model_registry",
                },
            },
            "b": {
                "annotation_id": "b", "prediction_id": "pred-b",
                "session_prefix": "session-1", "frame_idx": 4,
                "bbox": [40, 40, 60, 60],
                "human_annotation": {
                    "class_name": "Corail", "bbox": [40, 40, 60, 60],
                    "status": "false_positive",
                },
            },
            "other-session": {
                "annotation_id": "x", "prediction_id": "pred-x",
                "session_prefix": "session-2", "frame_idx": 4,
                "bbox": [1, 1, 5, 5],
                "human_annotation": {"class_name": "Poisson", "bbox": [1, 1, 5, 5]},
            },
        }

        overlays = build_frame_overlays(
            detections=detections, annotation_records=records,
            session_prefix="session-1", frame_idx=4,
        )

        self.assertEqual(len(overlays), 1)
        self.assertEqual(overlays[0]["source"], "human")
        self.assertEqual(overlays[0]["label"], "Corail")
        self.assertEqual(overlays[0]["bbox"], [12.0, 12.0, 34.0, 34.0])

    def test_unreviewed_prediction_remains_and_other_frames_are_excluded(self):
        current = SimpleNamespace(frame_idx=9, prediction_id="pred-9", class_name="Poisson")
        other = SimpleNamespace(frame_idx=10, prediction_id="pred-10", class_name="Corail")
        overlays = build_frame_overlays(
            detections=[current, other], annotation_records={},
            session_prefix="session-1", frame_idx=9,
        )
        self.assertEqual(overlays, [current])


    def test_malformed_persisted_annotation_is_ignored_safely(self):
        records = {
            "bad": {
                "session_prefix": "session-1", "frame_idx": 2,
                "human_annotation": {"class_name": "Poisson", "bbox": "invalid"},
            }
        }
        overlays = build_frame_overlays(
            detections=[], annotation_records=records,
            session_prefix="session-1", frame_idx=2,
        )
        self.assertEqual(overlays, [])

    def test_manual_missed_detection_is_shown_without_model_prediction(self):
        records = {
            "manual": {
                "annotation_id": "manual", "prediction_id": "manual",
                "session_prefix": "session-1", "frame_idx": 2,
                "bbox": [5, 6, 25, 30],
                "human_annotation": {
                    "class_name": "Poisson", "bbox": [5, 6, 25, 30],
                    "status": "missed_detection", "class_origin": "free_text",
                },
            }
        }
        overlays = build_frame_overlays(
            detections=[], annotation_records=records,
            session_prefix="session-1", frame_idx=2,
        )
        self.assertEqual(len(overlays), 1)
        self.assertEqual(overlays[0]["source"], "human")
        self.assertEqual(overlays[0]["status"], "missed_detection")
