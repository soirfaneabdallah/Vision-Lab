import unittest

import pandas as pd

from fishid.core.analysis_manager import AnalysisDataManager
from fishid.core.detection import Detection


class AnnotationAnalysisTests(unittest.TestCase):
    def _prediction(self, prediction_id="pred-1", class_name="Poisson", frame_idx=4):
        item = Detection(frame_idx=frame_idx, timestamp_ms=1000 * frame_idx,
                         class_id=0, class_name=class_name, confidence=0.91,
                         bbox=[10, 10, 40, 40], frame_width=100, frame_height=100)
        item.prediction_id = prediction_id
        item.track_key = None
        return item

    def test_human_correction_is_applied_without_losing_model_prediction(self):
        manager = AnalysisDataManager()
        record = {
            "annotation_id": "pred-1", "prediction_id": "pred-1",
            "frame_idx": 4, "timestamp_ms": 4000, "frame_width": 100, "frame_height": 100,
            "model_prediction": {"class_name": "Poisson", "class_id": 0,
                                "confidence": 0.91, "bbox": [10, 10, 40, 40]},
            "human_annotation": {"class_name": "Plastique", "bbox": [12, 12, 42, 42],
                                 "status": "class_error"},
        }
        manager.load_detections([self._prediction()], {"pred-1": record})
        row = manager.df_detections.iloc[0]
        self.assertEqual(row["class_name"], "Plastique")
        self.assertEqual(row["predicted_class"], "Poisson")
        self.assertEqual(row["source"], "human_validated")
        self.assertEqual(row["predicted_bbox"], [10.0, 10.0, 40.0, 40.0])
        self.assertEqual(row["human_bbox"], [12.0, 12.0, 42.0, 42.0])
        self.assertEqual(manager.confusion_matrix.loc["Plastique", "Poisson"], 1)
        metric = manager.classification_metrics.set_index("class_name")
        self.assertEqual(float(metric.loc["Plastique", "recall"]), 0.0)
        self.assertEqual(float(metric.loc["Poisson", "precision"]), 0.0)

    def test_manual_boxes_without_tracks_are_included_in_counts(self):
        manager = AnalysisDataManager()
        record = {
            "annotation_id": "manual-1", "prediction_id": "manual-1",
            "frame_idx": 1, "timestamp_ms": 1000, "frame_width": 100, "frame_height": 100,
            "human_annotation": {"class_name": "Déchet", "bbox": [5, 5, 25, 25],
                                 "status": "missed_detection"},
        }
        manager.load_detections([], {"manual-1": record})
        self.assertEqual(manager.detection_count, 1)
        self.assertEqual(manager.df_detections.iloc[0]["class_name"], "Déchet")
        self.assertEqual(int(manager.df_temporal_agg["count"].sum()), 1)
        self.assertTrue(pd.isna(manager.df_detections.iloc[0]["track_key"]))

    def test_no_prediction_means_no_fabricated_confusion_matrix(self):
        manager = AnalysisDataManager()
        record = {
            "annotation_id": "manual-2", "prediction_id": "manual-2",
            "frame_idx": 2, "timestamp_ms": 2000,
            "human_annotation": {"class_name": "Poisson", "bbox": [1, 1, 20, 20],
                                 "status": "missed_detection"},
        }
        manager.load_detections([], {"manual-2": record})
        self.assertTrue(manager.confusion_matrix.empty)
        self.assertTrue(manager.df_evaluation.empty)

    def test_multiple_untracked_boxes_in_same_frame_are_counted_separately(self):
        manager = AnalysisDataManager()
        records = {}
        for index, box in enumerate(([1, 1, 10, 10], [20, 20, 30, 30])):
            records[str(index)] = {
                "annotation_id": str(index), "prediction_id": str(index),
                "frame_idx": 1, "timestamp_ms": 1000, "frame_width": 100, "frame_height": 100,
                "human_annotation": {"class_name": "Poisson", "bbox": list(box),
                                     "status": "missed_detection"},
            }
        manager.load_detections([], records)
        self.assertEqual(manager.detection_count, 2)
        self.assertEqual(int(manager.df_temporal_agg["count"].sum()), 2)


    def test_false_positive_does_not_become_a_human_positive(self):
        manager = AnalysisDataManager()
        record = {
            "annotation_id": "pred-1", "prediction_id": "pred-1",
            "frame_idx": 4, "timestamp_ms": 4000, "frame_width": 100, "frame_height": 100,
            "model_prediction": {"class_name": "Poisson", "class_id": 0,
                                "confidence": 0.91, "bbox": [10, 10, 40, 40]},
            "human_annotation": {"class_name": "Poisson", "bbox": [10, 10, 40, 40],
                                 "status": "false_positive"},
        }
        manager.load_detections([self._prediction()], {"pred-1": record})
        self.assertEqual(len(manager.df_detections), 1)
        self.assertEqual(manager.df_detections.iloc[0]["source"], "model")
        self.assertEqual(manager.df_detections.iloc[0]["class_name"], "Poisson")
        self.assertTrue(manager.df_evaluation.empty)
        self.assertTrue(manager.confusion_matrix.empty)

    def test_deleted_manual_annotation_is_excluded_from_analysis(self):
        manager = AnalysisDataManager()
        record = {
            "annotation_id": "manual-deleted", "prediction_id": "manual-deleted",
            "frame_idx": 4, "timestamp_ms": 4000, "frame_width": 100, "frame_height": 100,
            "human_annotation": {"class_name": "Poisson", "bbox": [10, 10, 40, 40],
                                 "status": "deleted"},
        }
        manager.load_detections([], {"manual-deleted": record})
        self.assertTrue(manager.df_detections.empty)
        self.assertTrue(manager.df_evaluation.empty)


if __name__ == "__main__":
    unittest.main()


    def test_free_text_correction_is_descriptive_but_excluded_from_closed_set_metrics(self):
        manager = AnalysisDataManager()
        record = {
            "annotation_id": "pred-free", "prediction_id": "pred-free",
            "frame_idx": 5, "timestamp_ms": 5000, "frame_width": 100, "frame_height": 100,
            "model_prediction": {"class_name": "Plastique", "class_id": 2,
                                "confidence": 0.8, "bbox": [10, 10, 40, 40]},
            "human_annotation": {"class_name": "Déchet électronique",
                                 "bbox": [10, 10, 40, 40], "status": "class_error",
                                 "class_origin": "free_text"},
        }
        manager.load_detections([self._prediction("pred-free", "Plastique", 5)], {"pred-free": record})
        self.assertEqual(manager.df_detections.iloc[0]["class_name"], "Déchet électronique")
        self.assertEqual(manager.df_detections.iloc[0]["class_origin"], "free_text")
        self.assertTrue(manager.df_evaluation.empty)
        self.assertTrue(manager.confusion_matrix.empty)
