"""Tests d'intégration du rapport PDF scientifique."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from fishid.core.report_generator import ReportGenerator


class ReportGeneratorScientificTests(unittest.TestCase):
    def test_report_includes_optional_scientific_analysis(self):
        with tempfile.TemporaryDirectory() as temporary:
            metrics = pd.DataFrame([{
                "class_name": "Poisson", "support": 2,
                "precision": 1.0, "recall": 0.5, "f1_score": 2 / 3,
            }])
            evaluation = pd.DataFrame([
                {"y_true": "Poisson", "y_pred": "Poisson"},
                {"y_true": "Poisson", "y_pred": "Corail"},
            ])
            matrix = pd.DataFrame([[1, 1], [0, 0]], index=["Poisson", "Corail"], columns=["Poisson", "Corail"])
            temporal = pd.DataFrame([
                {"time_bin": 0.0, "class_name": "Poisson", "count": 1},
                {"time_bin": 1.0, "class_name": "Poisson", "count": 2},
                {"time_bin": 0.0, "class_name": "Corail", "count": 0},
                {"time_bin": 1.0, "class_name": "Corail", "count": 1},
            ])
            analysis = SimpleNamespace(
                evaluation_summary={"n_samples": 2, "accuracy": 0.5,
                    "macro_precision": 0.5, "macro_recall": 0.5,
                    "macro_f1_score": 0.5, "weighted_f1_score": 0.5},
                classification_metrics=metrics, df_evaluation=evaluation,
                df_detections=pd.DataFrame([{"source": "human"}, {"source": "model"}]),
                confusion_matrix=matrix, df_temporal_agg=temporal,
            )
            generator = ReportGenerator(output_dir=temporary, video_name="test.mp4", logo_path=None)
            path = generator.generate({"total": 2, "species": 2, "species_list": []}, {},
                                      filename="scientific.pdf", analysis_data=analysis)
            self.assertTrue(Path(path).is_file())
            self.assertGreater(Path(path).stat().st_size, 1000)

    def test_report_without_analysis_remains_supported(self):
        with tempfile.TemporaryDirectory() as temporary:
            generator = ReportGenerator(output_dir=temporary, logo_path=None)
            path = generator.generate({"total": 0, "species": 0}, {}, filename="basic.pdf")
            self.assertTrue(Path(path).is_file())


if __name__ == "__main__":
    unittest.main()
