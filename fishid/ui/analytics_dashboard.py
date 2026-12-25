"""Tableau de bord scientifique : observations validées, évaluation et exports."""
from __future__ import annotations

import json
import os
from datetime import datetime

import numpy as np
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QFrame,
    QTableWidget, QTableWidgetItem, QPushButton, QFileDialog, QMessageBox,
    QHeaderView, QTabWidget, QWidget, QAbstractItemView,
)

from fishid.core.publication import (
    build_publication_figure, build_confusion_matrix_figure,
)


class _Kpi(QFrame):
    def __init__(self, title, accent, parent=None):
        super().__init__(parent)
        self.setStyleSheet("QFrame{background:#142238;border:1px solid #2B405B;border-radius:10px;}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        label = QLabel(title)
        label.setStyleSheet("color:#9FB2CB;font-size:10px;font-weight:650;")
        self.value = QLabel("—")
        self.value.setStyleSheet(f"color:{accent};font-size:24px;font-weight:750;")
        layout.addWidget(label)
        layout.addWidget(self.value)


class _FigurePage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.figure = Figure(figsize=(8, 5), facecolor="white", constrained_layout=True)
        self.canvas = FigureCanvas(self.figure)
        layout.addWidget(self.canvas)

    def set_figure(self, figure):
        old_canvas = self.canvas
        self.figure = figure
        self.canvas = FigureCanvas(figure)
        self.layout().replaceWidget(old_canvas, self.canvas)
        old_canvas.deleteLater()
        self.canvas.draw()


class AnalyticsDashboard(QDialog):
    """Les observations corrigées alimentent les statistiques et l'évaluation."""

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("Vision Lab | Analyse scientifique")
        self.resize(1180, 820)
        self.setStyleSheet("""
            QDialog{background:#0B1525;color:#E5EDF8;}
            QLabel{color:#DCE6F4;}
            QPushButton{background:#1A3553;color:#EAF3FF;border:1px solid #355778;border-radius:7px;padding:8px 13px;font-weight:600;}
            QPushButton:hover{background:#244A70;}
            QTableWidget{background:#101E31;color:#E5EDF8;alternate-background-color:#14263D;border:1px solid #2B405B;gridline-color:#263B55;}
            QHeaderView::section{background:#172941;color:#BBD0E8;padding:8px;border:0;font-weight:700;}
            QTabWidget::pane{border:1px solid #2B405B;border-radius:8px;}
            QTabBar::tab{background:#142238;color:#BBD0E8;padding:9px 16px;border-top-left-radius:6px;border-top-right-radius:6px;}
            QTabBar::tab:selected{background:#244A70;color:white;}
        """)
        root = QVBoxLayout(self)
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Analyse des observations")
        title.setStyleSheet("font-size:22px;font-weight:750;color:#F4F8FD;")
        subtitle = QLabel("Prédictions du modèle et annotations humaines conservées séparément")
        subtitle.setStyleSheet("color:#8FA6C0;")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch()
        self.normalized = False
        self.normalize_button = QPushButton("Normaliser la matrice")
        self.normalize_button.setCheckable(True)
        self.normalize_button.toggled.connect(self._toggle_normalization)
        header.addWidget(self.normalize_button)
        self.export_button = QPushButton("Exporter les données")
        self.export_button.clicked.connect(self.export_data)
        header.addWidget(self.export_button)
        self.export_figure_button = QPushButton("Exporter la figure")
        self.export_figure_button.clicked.connect(self.export_figure)
        header.addWidget(self.export_figure_button)
        root.addLayout(header)

        cards = QGridLayout()
        self.kpis = [
            _Kpi("OBSERVATIONS", "#62B4F5"),
            _Kpi("CLASSES", "#F5B95C"),
            _Kpi("CONFIANCE MOYENNE", "#5AD6A0"),
            _Kpi("ÉCHANTILLONS ÉVALUÉS", "#C0A4FF"),
            _Kpi("ACCURACY CLASSIFICATION", "#F5B95C"),
        ]
        for i, card in enumerate(self.kpis):
            cards.addWidget(card, 0, i)
        root.addLayout(cards)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.overview_page = _FigurePage()
        self.tabs.addTab(self.overview_page, "Répartition")
        self.confusion_page = _FigurePage()
        self.tabs.addTab(self.confusion_page, "Matrice de confusion")
        self.metrics_page = QWidget()
        metrics_layout = QVBoxLayout(self.metrics_page)
        self.metrics_note = QLabel()
        self.metrics_note.setWordWrap(True)
        metrics_layout.addWidget(self.metrics_note)
        self.metrics_table = QTableWidget(0, 5)
        self.metrics_table.setHorizontalHeaderLabels(
            ["Classe", "Support", "Précision", "Rappel", "F1-score"]
        )
        self.metrics_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for col in range(1, 5):
            self.metrics_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.metrics_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.metrics_table.setAlternatingRowColors(True)
        metrics_layout.addWidget(self.metrics_table)
        self.tabs.addTab(self.metrics_page, "Métriques")
        self.data_page = QWidget()
        data_layout = QVBoxLayout(self.data_page)
        self.data_note = QLabel()
        self.data_note.setWordWrap(True)
        data_layout.addWidget(self.data_note)
        self.data_table = QTableWidget(0, 6)
        self.data_table.setHorizontalHeaderLabels(
            ["Classe", "Effectif", "Part (%)", "Confiance moyenne", "Surface moyenne (px²)", "Annotations humaines"]
        )
        self.data_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for col in range(1, 6):
            self.data_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.data_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.data_table.setAlternatingRowColors(True)
        data_layout.addWidget(self.data_table)
        self.tabs.addTab(self.data_page, "Données descriptives")

        footer = QHBoxLayout()
        self.meta = QLabel("Les indicateurs sont recalculés à partir des données disponibles.")
        self.meta.setStyleSheet("color:#8299B3;font-size:10px;")
        footer.addWidget(self.meta)
        footer.addStretch()
        close_button = QPushButton("Fermer")
        close_button.clicked.connect(self.accept)
        footer.addWidget(close_button)
        root.addLayout(footer)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self.refresh()

    def showEvent(self, event):
        self._timer.start(1200)
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    @staticmethod
    def _safe_mean(series):
        values = pd.to_numeric(series, errors="coerce").dropna()
        return float(values.mean()) if not values.empty else np.nan

    def refresh(self):
        df = getattr(self.manager, "df_detections", pd.DataFrame())
        if df is None or df.empty:
            for card in self.kpis:
                card.value.setText("0" if card is self.kpis[0] else "—")
            self.overview_page.figure.clear()
            self.overview_page.figure.text(.5, .5, "Aucune observation disponible", ha="center", va="center")
            self.overview_page.canvas.draw()
            self.confusion_page.figure.clear()
            self.confusion_page.figure.text(.5, .5, "Aucune annotation prédiction/référence appariée", ha="center", va="center")
            self.confusion_page.canvas.draw()
            self.metrics_table.setRowCount(0)
            self.data_table.setRowCount(0)
            self.metrics_note.setText("La matrice de confusion nécessite des annotations humaines liées à une prédiction du modèle.")
            return

        total = len(df)
        classes = sorted(df.class_name.dropna().astype(str).unique())
        confidence = self._safe_mean(df.confidence)
        duration = max(0.0, (float(df.timestamp_ms.max()) - float(df.timestamp_ms.min())) / 1000.0)
        evaluation = getattr(self.manager, "df_evaluation", pd.DataFrame())
        accuracy = float((evaluation.y_true == evaluation.y_pred).mean()) if not evaluation.empty else np.nan
        self.kpis[0].value.setText(f"{total:,}".replace(",", " "))
        self.kpis[1].value.setText(str(len(classes)))
        self.kpis[2].value.setText(f"{confidence:.1%}" if np.isfinite(confidence) else "—")
        self.kpis[3].value.setText(f"{len(evaluation):,}".replace(",", " "))
        self.kpis[4].value.setText(f"{accuracy:.1%}" if np.isfinite(accuracy) else "—")

        grouped = df.groupby("class_name", dropna=False).agg(
            count=("class_name", "size"),
            confidence=("confidence", "mean"),
            area=("bbox_area", "mean"),
            human=("source", lambda values: int(values.isin(["human", "human_validated"]).sum())),
        ).reset_index().sort_values("count", ascending=False)
        self.data_table.setRowCount(len(grouped))
        for row_idx, item in grouped.iterrows():
            values = [
                str(item.class_name), str(int(item["count"])),
                f"{100 * int(item['count']) / total:.1f}",
                f"{float(item.confidence):.3f}" if pd.notna(item.confidence) else "—",
                f"{float(item.area):.1f}" if pd.notna(item.area) else "—",
                str(int(item.human)),
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if col:
                    cell.setTextAlignment(Qt.AlignCenter)
                self.data_table.setItem(row_idx, col, cell)
        self.data_note.setText(
            f"Unité : une boîte observée (non un individu unique si aucun identifiant de suivi n'existe). "
            f"Durée couverte : {duration:.2f} s. Les surfaces sont calculées à partir des rectangles XYXY."
        )

        self.overview_page.figure.clear()
        ax = self.overview_page.figure.add_subplot(111)
        palette = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#333333"]
        ax.bar(grouped.class_name.astype(str), grouped["count"], color=[palette[i % len(palette)] for i in range(len(grouped))])
        ax.set_title("Nombre d'observations par classe", loc="left", fontweight="semibold")
        ax.set_xlabel("Classe")
        ax.set_ylabel("Nombre de boîtes annotées / détectées")
        ax.tick_params(axis="x", rotation=25)
        ax.grid(axis="y", linestyle="--", linewidth=.5, alpha=.5)
        ax.set_axisbelow(True)
        self.overview_page.figure.tight_layout()
        self.overview_page.canvas.draw()

        self._refresh_evaluation()
        self.meta.setText(
            f"{total:,} observations · {len(classes)} classes · {len(evaluation)} paires évaluables · "
            f"actualisé {datetime.now():%d/%m/%Y %H:%M:%S}"
        )

    def _refresh_evaluation(self):
        matrix = getattr(self.manager, "confusion_matrix", pd.DataFrame())
        evaluation = getattr(self.manager, "df_evaluation", pd.DataFrame())
        self.confusion_page.figure.clear()
        if matrix is None or matrix.empty:
            self.confusion_page.figure.text(
                .5, .55, "Matrice indisponible : aucune paire prédiction / vérité terrain.",
                ha="center", va="center", fontsize=11,
            )
            self.confusion_page.figure.text(
                .5, .43,
                "Importez des images annotées puis lancez l'inférence, ou corrigez une prédiction existante.",
                ha="center", va="center", fontsize=9,
            )
            self.metrics_note.setText(
                "Aucune métrique de classification n'est calculée. Les annotations manuelles sans prédiction "
                "constituent une vérité terrain utile, mais ne sont pas des prédictions évaluées."
            )
            self.metrics_table.setRowCount(0)
            self.confusion_page.canvas.draw()
            return
        figure = build_confusion_matrix_figure(matrix, normalize=self.normalized)
        self.confusion_page.set_figure(figure)
        metrics = getattr(self.manager, "classification_metrics", pd.DataFrame())
        self.metrics_table.setRowCount(len(metrics))
        for row_idx, item in metrics.iterrows():
            values = [
                str(item.class_name), str(int(item.support)),
                f"{float(item.precision):.3f}", f"{float(item.recall):.3f}",
                f"{float(item.f1_score):.3f}",
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if col:
                    cell.setTextAlignment(Qt.AlignCenter)
                self.metrics_table.setItem(row_idx, col, cell)
        accuracy = float((evaluation.y_true == evaluation.y_pred).mean())
        summary = getattr(self.manager, "evaluation_summary", {})
        self.metrics_note.setText(
            f"Évaluation de classification sur {len(evaluation)} annotations appariées. "
            f"Accuracy : {accuracy:.3f} · F1 macro : {summary.get('macro_f1_score', 0.0):.3f} · "
            f"F1 micro : {getattr(self.manager, 'evaluation_summary', {}).get('micro_f1_score', 0.0):.3f} · "
            f"F1 pondéré : {getattr(self.manager, 'evaluation_summary', {}).get('weighted_f1_score', 0.0):.3f}. "
            "Les annotations « détection manquée » sont exclues de cette matrice. "
            "mAP/IoU et courbes ROC/PR restent indisponibles tant que toutes les boîtes de référence "
            "et les scores par classe ne sont pas enregistrés."
        )

    def _toggle_normalization(self, checked):
        self.normalized = bool(checked)
        self.normalize_button.setText("Afficher les effectifs" if checked else "Normaliser la matrice")
        self._refresh_evaluation()

    def export_data(self):
        df = getattr(self.manager, "df_detections", pd.DataFrame())
        if df is None or df.empty:
            QMessageBox.information(self, "Export", "Aucune donnée à exporter.")
            return
        path, selected = QFileDialog.getSaveFileName(
            self, "Exporter les données d'analyse",
            f"visionlab_analysis_{datetime.now():%Y%m%d_%H%M%S}.xlsx",
            "Classeur Excel (*.xlsx);;CSV (*.csv);;JSON (*.json)",
        )
        if not path:
            return
        suffix = os.path.splitext(path)[1].lower()
        if not suffix:
            suffix = ".xlsx" if "Excel" in selected else ".csv" if "CSV" in selected else ".json"
            path += suffix
        try:
            observations = df.copy()
            if "bbox" in observations:
                observations["bbox"] = observations["bbox"].apply(json.dumps)
            if suffix == ".csv":
                observations.to_csv(path, index=False, sep=";", encoding="utf-8-sig")
            elif suffix == ".json":
                payload = {
                    "metadata": {
                        "application": "Vision Lab",
                        "exported_at": datetime.now().astimezone().isoformat(),
                        "observation_unit": "bounding_box",
                        "evaluation_pair_count": len(getattr(self.manager, "df_evaluation", [])),
                    },
                    "observations": observations.replace({np.nan: None}).to_dict(orient="records"),
                    "classification_evaluation": getattr(self.manager, "df_evaluation", pd.DataFrame()).replace({np.nan: None}).to_dict(orient="records"),
                    "confusion_matrix": getattr(self.manager, "confusion_matrix", pd.DataFrame()).to_dict(),
                    "class_metrics": getattr(self.manager, "classification_metrics", pd.DataFrame()).to_dict(orient="records"),
                    "evaluation_summary": getattr(self.manager, "evaluation_summary", {}),
                }
                with open(path, "w", encoding="utf-8") as stream:
                    json.dump(payload, stream, ensure_ascii=False, indent=2, default=str)
            elif suffix == ".xlsx":
                with pd.ExcelWriter(path, engine="openpyxl") as writer:
                    observations.to_excel(writer, sheet_name="Observations", index=False)
                    getattr(self.manager, "df_evaluation", pd.DataFrame()).to_excel(writer, sheet_name="Evaluation", index=False)
                    matrix = getattr(self.manager, "confusion_matrix", pd.DataFrame())
                    matrix.to_excel(writer, sheet_name="Confusion matrix")
                    if not matrix.empty:
                        normalized = matrix.div(matrix.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
                        normalized.to_excel(writer, sheet_name="Confusion normalized")
                    getattr(self.manager, "classification_metrics", pd.DataFrame()).to_excel(writer, sheet_name="Class metrics", index=False)
                    pd.DataFrame([getattr(self.manager, "evaluation_summary", {})]).to_excel(writer, sheet_name="Evaluation summary", index=False)
                    getattr(self.manager, "df_temporal_agg", pd.DataFrame()).to_excel(writer, sheet_name="Temporal", index=False)
            else:
                raise ValueError("Format d'export non pris en charge.")
            QMessageBox.information(self, "Export terminé", f"Données enregistrées :\n{path}")
        except (OSError, ValueError, ImportError) as exc:
            QMessageBox.critical(self, "Échec de l'export", str(exc))

    def export_figure(self):
        if not getattr(self.manager, "has_data", False):
            QMessageBox.information(self, "Figure", "Aucune donnée à représenter.")
            return
        path, selected = QFileDialog.getSaveFileName(
            self, "Exporter une figure scientifique",
            f"visionlab_figure_{datetime.now():%Y%m%d_%H%M%S}.pdf",
            "PDF vectoriel (*.pdf);;SVG vectoriel (*.svg);;PNG haute résolution (*.png)",
        )
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".pdf" if "PDF" in selected else ".svg" if "SVG" in selected else ".png"
        try:
            if self.tabs.currentWidget() is self.confusion_page:
                matrix = getattr(self.manager, "confusion_matrix", pd.DataFrame())
                if matrix.empty:
                    raise ValueError("Aucune paire prédiction / vérité terrain à représenter.")
                fig = build_confusion_matrix_figure(matrix, normalize=self.normalized)
            else:
                df = self.manager.df_detections
                data = df.groupby("class_name").size().rename("count").reset_index()
                data["time_bin"] = 0
                fig = build_publication_figure(
                    data, plot_type="class_bar",
                    title="Observation count by class",
                    interval_label="Observation set",
                )
            fig.savefig(path, dpi=600, bbox_inches="tight", facecolor="white")
            fig.clear()
            QMessageBox.information(self, "Figure exportée", f"Figure enregistrée :\n{path}")
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.critical(self, "Échec de l'export", str(exc))
