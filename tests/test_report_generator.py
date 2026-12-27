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

    def test_report_supports_detection_map50_and_per_class_ap50(self):
        with tempfile.TemporaryDirectory() as temporary:
            metrics = pd.DataFrame([{
                "class_name": "Poisson", "support": 3,
                "precision": 0.8, "recall": 0.7, "f1_score": 0.74, "ap50": 0.76,
            }])
            evaluation = pd.DataFrame([
                {"y_true": "Poisson", "y_pred": "Poisson"},
                {"y_true": "__background__", "y_pred": "Poisson"},
                {"y_true": "Poisson", "y_pred": "__missed__"},
            ])
            analysis = SimpleNamespace(
                evaluation_summary={
                    "n_samples": 3, "map50": 0.76, "macro_ap50": 0.76,
                    "macro_precision": 0.8, "macro_recall": 0.7,
                    "macro_f1_score": 0.74, "weighted_f1_score": 0.74,
                },
                classification_metrics=metrics,
                df_evaluation=evaluation,
                df_detections=pd.DataFrame(),
                confusion_matrix=pd.DataFrame(),
                df_temporal_agg=pd.DataFrame(),
            )
            generator = ReportGenerator(output_dir=temporary, video_name="test.mp4", logo_path=None)
            path = generator.generate({"total": 3, "species": 1, "species_list": []}, {},
                                      filename="detection.pdf", analysis_data=analysis)
            self.assertTrue(Path(path).is_file())
            self.assertGreater(Path(path).stat().st_size, 1000)

    def test_footer_allocates_space_for_page_and_author_without_overflow(self):
        from unittest.mock import patch
        from fishid.core.report_generator import FishIDPDF

        pdf = FishIDPDF(logo_path=None, author="Équipe scientifique")
        pdf.alias_nb_pages()
        pdf.add_page()
        with patch.object(pdf, "set_x", wraps=pdf.set_x) as set_x, \
             patch.object(pdf, "cell", wraps=pdf.cell) as cell:
            pdf.footer()
        self.assertEqual(set_x.call_args_list[0].args[0], pdf.l_margin)
        footer_cells = [
            call for call in cell.call_args_list
            if len(call.args) >= 3
            and isinstance(call.args[2], str)
            and call.args[2].startswith(("Page ", "Créé par "))
        ]
        self.assertEqual(len(footer_cells), 2)
        self.assertTrue(footer_cells[0].args[2].startswith("Page "))
        self.assertTrue(footer_cells[1].args[2].startswith("Créé par "))
        first_width = footer_cells[0].args[0]
        second_width = footer_cells[1].args[0]
        self.assertGreater(first_width, 0)
        self.assertGreater(second_width, 0)
        self.assertAlmostEqual(first_width + second_width, pdf.w - pdf.l_margin - pdf.r_margin)

    def test_report_without_analysis_remains_supported(self):
        with tempfile.TemporaryDirectory() as temporary:
            generator = ReportGenerator(output_dir=temporary, logo_path=None)
            path = generator.generate({"total": 0, "species": 0}, {}, filename="basic.pdf")
            self.assertTrue(Path(path).is_file())


if __name__ == "__main__":
    unittest.main()
