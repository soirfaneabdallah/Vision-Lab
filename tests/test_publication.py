import tempfile
import unittest
from pathlib import Path

import pandas as pd

from fishid.core.publication import build_publication_figure, build_confusion_matrix_figure, save_publication_figure


class PublicationFigureTests(unittest.TestCase):
    def test_publication_figure_builds_from_temporal_data(self):
        data = pd.DataFrame({
            "time_bin": [0, 5, 10, 0, 5, 10],
            "class_name": ["Fish A", "Fish A", "Fish A", "Fish B", "Fish B", "Fish B"],
            "count": [3, 5, 4, 2, 1, 6],
        })
        figure = build_publication_figure(
            data,
            plot_type="line",
            selected_classes=["Fish A", "Fish B"],
            title="Abundance through time",
        )
        self.assertEqual(len(figure.axes), 1)
        self.assertEqual(figure.axes[0].get_title(loc="left"), "Abundance through time")
        self.assertEqual(len(figure.axes[0].lines), 2)

    def test_publication_abundance_bar_chart(self):
        data = pd.DataFrame({
            "time_bin": [0, 0],
            "class_name": ["Plastic", "Metal"],
            "count": [12, 8],
        })
        figure = build_publication_figure(data, plot_type="class_bar")
        self.assertEqual(len(figure.axes[0].patches), 2)

    def test_publication_figure_rejects_empty_data(self):
        with self.assertRaisesRegex(ValueError, "Données temporelles insuffisantes"):
            build_publication_figure(pd.DataFrame())


    def test_confusion_matrix_figure_supports_raw_and_normalized_values(self):
        matrix = pd.DataFrame([[8, 2], [1, 9]], index=["Fish A", "Fish B"], columns=["Fish A", "Fish B"])
        raw = build_confusion_matrix_figure(matrix)
        normalized = build_confusion_matrix_figure(matrix, normalize=True)
        self.assertEqual(len(raw.axes), 2)
        self.assertEqual(len(normalized.axes), 2)
        self.assertEqual(raw.axes[0].get_xlabel(), "Classe prédite")
        self.assertEqual(normalized.axes[0].images[0].get_array()[0, 0], 0.8)

    def test_publication_export_writes_pdf_svg_and_png(self):
        data = pd.DataFrame({
            "time_bin": [0, 5, 10],
            "class_name": ["Fish A", "Fish A", "Fish A"],
            "count": [3, 5, 4],
        })
        with tempfile.TemporaryDirectory() as temporary:
            for extension in ("pdf", "svg", "png"):
                with self.subTest(extension=extension):
                    path = Path(temporary) / f"figure.{extension}"
                    save_publication_figure(
                        data, str(path), title="Test figure", dpi=150
                    )
                    self.assertTrue(path.is_file())
                    self.assertGreater(path.stat().st_size, 100)


if __name__ == "__main__":
    unittest.main()
