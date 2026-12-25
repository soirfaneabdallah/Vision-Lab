import unittest

from fishid.core.analysis_manager import AnalysisDataManager
from fishid.core.detection import Detection


class AnalysisDataManagerTests(unittest.TestCase):
    def test_preserves_original_frame_dimensions(self):
        detection = Detection(
            frame_idx=12,
            timestamp_ms=400,
            class_id=2,
            class_name="Poisson A",
            confidence=0.91,
            bbox=[100, 50, 300, 250],
            frame_width=1920,
            frame_height=1080,
        )
        manager = AnalysisDataManager()
        manager.load_detections([detection])

        row = manager.df_detections.iloc[0]
        self.assertEqual(row["frame_width"], 1920)
        self.assertEqual(row["frame_height"], 1080)


if __name__ == "__main__":
    unittest.main()
