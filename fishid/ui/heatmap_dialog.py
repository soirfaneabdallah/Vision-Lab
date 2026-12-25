"""Spatial distribution of detected objects using original frame dimensions."""
from __future__ import annotations

from datetime import datetime
import os

import matplotlib
import numpy as np
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
)

from fishid.core.analysis_manager import AnalysisDataManager


class HeatmapDialog(QDialog):
    def __init__(self, parent=None, analysis_manager: AnalysisDataManager = None):
        super().__init__(parent)
        self.analysis_manager = analysis_manager
        self._has_heatmap = False
        self._heatmap = None
        self.setWindowTitle("Carte de densité spatiale — Vision Lab")
        self.setMinimumSize(900, 700)
        self.setModal(True)

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Classe :"))
        self.class_combo = QComboBox()
        self.class_combo.addItem("Toutes les classes")
        self.populate_class_combo()
        self.class_combo.currentTextChanged.connect(self.update_plot)
        controls.addWidget(self.class_combo)

        self.export_button = QPushButton("Exporter la figure")
        self.export_button.clicked.connect(self._export_figure)
        controls.addWidget(self.export_button)
        self.export_matrix_button = QPushButton("Exporter matrice CSV")
        self.export_matrix_button.clicked.connect(self._export_matrix_csv)
        controls.addWidget(self.export_matrix_button)
        controls.addStretch()

        close_button = QPushButton("Fermer")
        close_button.clicked.connect(self.close)
        controls.addWidget(close_button)
        layout.addLayout(controls)

        self.figure = Figure(figsize=(9, 7), dpi=110, facecolor="white")
        self.canvas = FigureCanvas(self.figure)
        layout.addWidget(self.canvas)
        self.update_plot()

    def populate_class_combo(self):
        if self.analysis_manager and hasattr(self.analysis_manager, "all_class_names"):
            self.class_combo.addItems(sorted(self.analysis_manager.all_class_names))

    def update_plot(self):
        self.figure.clear()
        self._has_heatmap = False
        self._heatmap = None
        manager = self.analysis_manager
        if manager is None or manager.df_detections is None or manager.df_detections.empty:
            self._show_no_data("Aucune observation disponible.")
            return

        selected_class = self.class_combo.currentText()
        data = manager.df_detections
        if selected_class != "Toutes les classes":
            data = data[data["class_name"] == selected_class]
        if data.empty:
            self._show_no_data(f"Aucune observation pour « {selected_class} ».")
            return

        required = {"x_min", "x_max", "y_min", "y_max", "frame_width", "frame_height"}
        if not required.issubset(data.columns):
            self._show_no_data("Dimensions originales des images absentes. Relancez une analyse avec cette version.")
            return

        numeric = data[list(required)].apply(lambda column: np.asarray(column, dtype=float))
        width = numeric["frame_width"]
        height = numeric["frame_height"]
        valid_dimensions = (width > 0) & (height > 0)
        if not valid_dimensions.any():
            self._show_no_data("Dimensions des images invalides.")
            return

        x = ((numeric["x_min"] + numeric["x_max"]) / 2) / width
        y = ((numeric["y_min"] + numeric["y_max"]) / 2) / height
        valid = (
            valid_dimensions
            & np.isfinite(x) & np.isfinite(y)
            & (x >= 0) & (x <= 1)
            & (y >= 0) & (y <= 1)
        )
        x = x[valid]
        y = y[valid]
        if len(x) == 0:
            self._show_no_data("Aucune coordonnée spatiale valide.")
            return

        heatmap, _, _ = np.histogram2d(
            x, y, bins=24, range=[[0, 1], [0, 1]]
        )
        self._heatmap = heatmap
        ax = self.figure.add_subplot(111)
        image = ax.imshow(
            heatmap.T,
            origin="lower",
            extent=(0, 1, 0, 1),
            cmap="magma",
            interpolation="nearest",
            aspect="equal",
        )
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.set_xticks(np.linspace(0, 1, 5))
        ax.set_yticks(np.linspace(0, 1, 5))
        ax.set_xlabel("Position horizontale normalisée (centre de la boîte)")
        ax.set_ylabel("Position verticale normalisée (centre de la boîte)")
        ax.set_title(
            f"Densité spatiale — {selected_class} · {len(x)} observations",
            loc="left",
            fontweight="semibold",
        )
        ax.grid(color="white", linewidth=0.45, alpha=0.25)
        colorbar = self.figure.colorbar(image, ax=ax, shrink=0.88)
        colorbar.set_label("Occurrences de détection par cellule")
        self._has_heatmap = True
        self.figure.text(
            0.99, 0.01,
            "Positions normalisées par rapport aux dimensions de chaque frame.",
            ha="right", va="bottom", fontsize=8, color="#555555",
        )
        self.figure.tight_layout()
        self.canvas.draw()

    def _export_figure(self):
        if not self._has_heatmap:
            QMessageBox.information(
                self, "Export impossible", "Aucune carte de densité exploitable à exporter."
            )
            return
        default_name = f"visionlab_spatial_heatmap_{datetime.now():%Y%m%d_%H%M%S}.pdf"
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Exporter la carte de densité",
            default_name,
            "PDF vectoriel (*.pdf);;SVG vectoriel (*.svg);;PNG haute résolution (*.png)",
        )
        if not path:
            return
        suffix = os.path.splitext(path)[1].lower()
        if not suffix:
            suffix = ".pdf" if "PDF" in selected_filter else ".svg" if "SVG" in selected_filter else ".png"
            path += suffix
        if suffix not in {".pdf", ".svg", ".png"}:
            QMessageBox.warning(self, "Format non pris en charge", "Choisissez PDF, SVG ou PNG.")
            return
        try:
            with matplotlib.rc_context({"pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none"}):
                self.figure.savefig(
                    path, dpi=600, bbox_inches="tight", facecolor="white",
                    metadata={"Creator": "Vision Lab", "Title": "Spatial detection density"},
                )
            QMessageBox.information(
                self, "Figure exportée",
                f"Carte enregistrée :\\n{path}\\nPDF/SVG vectoriel · PNG 600 DPI.",
            )
        except OSError as exc:
            QMessageBox.critical(self, "Échec de l'export", str(exc))

    def _export_matrix_csv(self):
        if self._heatmap is None:
            QMessageBox.information(
                self, "Export impossible", "Aucune matrice de densité à exporter."
            )
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exporter la matrice de densité",
            f"visionlab_spatial_density_{datetime.now():%Y%m%d_%H%M%S}.csv",
            "CSV (*.csv)",
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            np.savetxt(
                path,
                self._heatmap.T,
                delimiter=";",
                fmt="%.6f",
                header="Rows=normalized_y_bins;Columns=normalized_x_bins;Bins=24",
                encoding="utf-8",
            )
            QMessageBox.information(
                self, "Matrice exportée",
                f"Matrice 24 × 24 enregistrée :\\n{path}",
            )
        except OSError as exc:
            QMessageBox.critical(self, "Échec de l'export", str(exc))

    def _show_no_data(self, message):
        ax = self.figure.add_subplot(111)
        ax.text(
            0.5, 0.5, message,
            ha="center", va="center",
            transform=ax.transAxes, fontsize=12, color="#64748B",
            wrap=True,
        )
        ax.set_title("Carte de densité spatiale")
        ax.set_axis_off()
        self.canvas.draw()
